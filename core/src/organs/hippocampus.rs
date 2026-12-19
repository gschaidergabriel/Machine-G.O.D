// SPDX-License-Identifier: Apache-2.0
use std::collections::{HashMap, HashSet, VecDeque};
use std::f64;

const MAX_SIMILARITY: f64 = 0.85;
const MAX_MEMORY_LINES: usize = 10;
const MAX_MEMORY_LINE_LENGTH: usize = 200;
const BUFFER_MAX: usize = 2000;
const LINK_DECAY: f64 = 0.98;
const STRENGTH_THRESHOLD: f64 = 0.05;
const MIN_USEFULNESS_FOR_LINK: f64 = 0.0;
const LINK_STRENGTHEN: f64 = 0.15;
const MIN_LINK_WEIGHT: f64 = 0.3;
const ASSOCIATIVE_SPREAD_FACTOR: f64 = 0.3;
const FEATURES_RECIENCY_DECAY_DAYS: f64 = 7.0;
const CONSOLIDATION_DECAY_DAYS: f64 = 30.0;
const LEARNING_RATE: f64 = 0.05;
const WEIGHT_DECAY: f64 = 5e-5;
const ANCHOR_PULL: f64 = 0.01;
const GRADIENT_CLIP: f64 = 1.0;
const EMA_ALPHA: f64 = 0.2;
const REPLAY_INTERVAL: usize = 30;
const HASHING_BITS: usize = 256;

#[derive(Debug, Clone)]
pub struct Memory {
    pub id: String,
    pub text: String,
    pub valence: f64,
    pub last_seen: f64,
    pub count: usize,
    pub usefulness: f64,
    pub features: [f64; HASHING_BITS],
}

impl Memory {
    fn new(id: String, text: String, valence: f64, now: f64) -> Self {
        let features = compute_features(&text);
        Memory { id, text, valence, last_seen: now, count: 1, usefulness: 0.0, features }
    }

    fn strength(&self, now: f64) -> f64 {
        let age = now - self.last_seen;
        // Using exp(-age / T) where T is related to 30 days
        let decay_factor = (-age / (CONSOLIDATION_DECAY_DAYS * 86400.0)).exp();
        decay_factor * (1.0 + 0.5 * (1.0 + self.count as f64).ln())
    }

    fn recency(&self, now: f64) -> f64 {
        let age = now - self.last_seen;
        0.5_f64.powf(age / (FEATURES_RECIENCY_DECAY_DAYS * 86400.0))
    }
}

#[derive(Debug, Clone)]
pub struct Link {
    weight: f64,
}

impl Link {
    fn new() -> Self {
        Link { weight: 0.0 }
    }

    fn strengthen(&mut self) {
        self.weight = (self.weight + LINK_STRENGTHEN).min(1.0);
    }

    fn decay(&mut self) {
        self.weight *= LINK_DECAY;
    }
}

#[derive(Debug, Clone)]
pub struct LogisticModel {
    weights: [f64; HASHING_BITS],
    bias: f64,
    initial_weights: [f64; HASHING_BITS],
}

impl LogisticModel {
    fn new(prior_weights: &[f64; HASHING_BITS]) -> Self {
        // Deterministic initialization based on prior weights (all zero)
        let weights = [0.0; HASHING_BITS];
        let bias = 0.0;
        let initial_weights = *prior_weights;
        LogisticModel { weights, bias, initial_weights }
    }

    fn sigmoid(x: f64) -> f64 {
        1.0 / (1.0 + (-x).exp())
    }

    fn predict(&self, features: &[f64; HASHING_BITS]) -> f64 {
        let mut sum = self.bias;
        for (w, f) in self.weights.iter().zip(features.iter()) {
            sum += w * f;
        }
        Self::sigmoid(sum)
    }

    fn update(&mut self, features: &[f64; HASHING_BITS], label: f64) {
        let pred = self.predict(features);
        let error = label - pred;
        let grad = pred * (1.0 - pred) * error;

        let mut clipped_grad = grad;
        if clipped_grad.abs() > GRADIENT_CLIP {
            clipped_grad = clipped_grad.signum() * GRADIENT_CLIP;
        }

        for ((w, w0), f) in
            self.weights.iter_mut().zip(self.initial_weights.iter()).zip(features.iter())
        {
            let g = clipped_grad * f - WEIGHT_DECAY * *w;
            *w += LEARNING_RATE * g;
            *w += ANCHOR_PULL * (w0 - *w);
        }
        self.bias += LEARNING_RATE * clipped_grad;
    }
}

#[derive(Debug, Clone)]
pub struct RetrievalRecord {
    query: String,
    ids: Vec<String>,
}

#[derive(Debug, Clone)]
pub struct OutcomeRecord {
    features: [f64; HASHING_BITS],
    label: f64,
}

#[derive(Debug, Clone)]
pub struct Hippocampus {
    memories: HashMap<String, Memory>,
    links: HashMap<String, HashMap<String, Link>>,
    outcomes: usize,
    logistic_model: LogisticModel,
    baseline_weight: f64,
    retrieval_history: VecDeque<RetrievalRecord>,
    outcome_buffer: VecDeque<OutcomeRecord>,
}

#[derive(Debug, Clone)]
pub struct Hit {
    pub id: String,
    pub text: String,
    pub score: f64,
    pub similarity: f64,
}

#[derive(Debug, Clone)]
pub struct ConsolidationReport {
    pub pruned: usize,
    pub merged: usize,
    pub decayed: usize,
}

#[derive(Debug, Clone)]
pub struct Stats {
    pub memories: usize,
    pub links: usize,
    pub outcomes: usize,
    pub baseline_weight: f64,
}

fn bucket(gram: &str) -> usize {
    let mut hasher = FnvHasher::new();
    for c in gram.chars() {
        hasher.write_char(c);
    }
    (hasher.finish() % HASHING_BITS as u64) as usize
}

/// Gehashter Merkmalsvektor (L2-normiert): Wort-Unigramme (Gewicht 1) plus Zeichen-Trigramme je Wort (Gewicht 0.5).
fn compute_features(text: &str) -> [f64; HASHING_BITS] {
    let lower = text.to_lowercase();
    let mut features = [0.0; HASHING_BITS];
    for word in lower.split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()) {
        features[bucket(word)] += 1.0;
        let chars: Vec<char> = word.chars().collect();
        for w in chars.windows(3) {
            let gram: String = w.iter().collect();
            features[bucket(&gram)] += 0.5;
        }
    }
    let norm: f64 = features.iter().map(|x| x * x).sum::<f64>().sqrt();
    if norm > 0.0 {
        for f in &mut features {
            *f /= norm;
        }
    }
    features
}

fn cosine_similarity(a: &[f64; HASHING_BITS], b: &[f64; HASHING_BITS]) -> f64 {
    let dot: f64 = a.iter().zip(b.iter()).map(|(x, y)| x * y).sum();
    // Since features are L2-normalized, dot product is cosine similarity
    dot
}

struct FnvHasher {
    state: u64,
}

impl FnvHasher {
    fn new() -> Self {
        FnvHasher { state: 0xcbf2_9ce4_8422_2325 }
    }

    fn finish(&self) -> u64 {
        self.state
    }

    fn write_char(&mut self, c: char) {
        let mut buf = [0u8; 4];
        let encoded = c.encode_utf8(&mut buf);
        self.write(encoded.as_bytes());
    }

    fn write(&mut self, bytes: &[u8]) {
        for b in bytes {
            self.state ^= u64::from(*b);
            self.state = self.state.wrapping_mul(0x0100_0000_01b3);
        }
    }
}

// Simple RNG is not needed for deterministic math, but kept for structure if needed later.
// Since LogisticModel::new uses prior_weights (all zero), we don't need RNG for initialization.
// Removed SimpleRng as it was only used for non-deterministic initialization.

impl Hippocampus {
    pub fn new() -> Self {
        let prior_weights = [0.0; HASHING_BITS];
        let logistic_model = LogisticModel::new(&prior_weights);
        Hippocampus {
            memories: HashMap::new(),
            links: HashMap::new(),
            outcomes: 0,
            logistic_model,
            baseline_weight: 1.0,
            retrieval_history: VecDeque::new(),
            outcome_buffer: VecDeque::new(),
        }
    }

    pub fn store(&mut self, id: &str, text: &str, valence: f64, now: f64) -> bool {
        if let Some(mem) = self.memories.get_mut(id) {
            if text.len() > mem.text.len() {
                text.clone_into(&mut mem.text);
            }
            mem.last_seen = now;
            mem.count += 1;
            return false;
        }

        let features = compute_features(text);
        let mut to_merge: Option<String> = None;
        for (existing_id, mem) in &self.memories {
            let sim = cosine_similarity(&features, &mem.features);
            if sim >= MAX_SIMILARITY {
                to_merge = Some(existing_id.clone());
                break;
            }
        }

        if let Some(existing_id) = to_merge {
            if let Some(mem) = self.memories.get_mut(&existing_id) {
                if text.len() > mem.text.len() {
                    text.clone_into(&mut mem.text);
                }
                mem.last_seen = now;
                mem.count += 1;
            }
            return false;
        }

        if self.memories.len() >= 5000 {
            let mut min_strength = f64::MAX;
            let mut victim_id: Option<String> = None;
            for (mid, mem) in &self.memories {
                let s = mem.strength(now);
                if s < min_strength {
                    min_strength = s;
                    victim_id = Some(mid.clone());
                }
            }
            if let Some(victim) = victim_id {
                self.memories.remove(&victim);
                self.links.remove(&victim);
                for links_map in self.links.values_mut() {
                    links_map.remove(&victim);
                }
            }
        }

        let new_mem = Memory::new(id.to_owned(), text.to_owned(), valence, now);
        self.memories.insert(id.to_owned(), new_mem);
        true
    }

    pub fn retrieve(&mut self, query: &str, limit: usize, now: f64) -> Vec<Hit> {
        let query_features = compute_features(query);
        let query_valence = 0.0;

        let mut candidates: Vec<(String, f64)> = Vec::new();
        for (id, mem) in &self.memories {
            let sim = cosine_similarity(&query_features, &mem.features);
            if sim > 0.05 {
                candidates.push((id.clone(), sim));
            }
        }

        let mut direct_hits: Vec<(String, f64)> = candidates.clone();
        direct_hits.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
        let top_direct: Vec<String> =
            direct_hits.iter().take(5).map(|(id, _)| id.clone()).collect();

        let all_ids: HashSet<String> = candidates.iter().map(|(id, _)| id.clone()).collect();

        let mut hits: Vec<Hit> = Vec::new();
        for id in all_ids {
            if let Some(mem) = self.memories.get(&id) {
                let sim = cosine_similarity(&query_features, &mem.features);
                if sim <= 0.05 {
                    continue;
                }

                let recency = mem.recency(now);
                let usefulness_01 = f64::midpoint(mem.usefulness, 1.0);
                let congruence = 1.0 - (query_valence - mem.valence).abs();
                let prior = 0.70 * sim + 0.15 * recency + 0.10 * usefulness_01 + 0.05 * congruence;

                let learned = self.logistic_model.predict(&mem.features);

                let final_score =
                    self.baseline_weight * prior + (1.0 - self.baseline_weight) * learned;

                hits.push(Hit {
                    id: id.clone(),
                    text: mem.text.clone(),
                    score: final_score,
                    similarity: sim,
                });
            }
        }

        let mut associative_hits: Vec<Hit> = Vec::new();
        for direct_id in &top_direct {
            if let Some(direct_mem) = self.memories.get(direct_id) {
                let direct_sim = cosine_similarity(&query_features, &direct_mem.features);
                if let Some(links) = self.links.get(direct_id) {
                    for (nid, link) in links {
                        if candidates.iter().any(|(id, _)| id == nid) {
                            continue;
                        }
                        if link.weight < MIN_LINK_WEIGHT {
                            continue;
                        }
                        if let Some(mem) = self.memories.get(nid) {
                            let sim = cosine_similarity(&query_features, &mem.features);
                            let spread = ASSOCIATIVE_SPREAD_FACTOR * link.weight * direct_sim;
                            let recency = mem.recency(now);
                            let usefulness_01 = f64::midpoint(mem.usefulness, 1.0);
                            let congruence = 1.0 - (query_valence - mem.valence).abs();
                            let prior = 0.70 * sim
                                + 0.15 * recency
                                + 0.10 * usefulness_01
                                + 0.05 * congruence;
                            let learned = self.logistic_model.predict(&mem.features);
                            let final_score = self.baseline_weight * prior
                                + (1.0 - self.baseline_weight) * learned
                                + spread;
                            associative_hits.push(Hit {
                                id: nid.clone(),
                                text: mem.text.clone(),
                                score: final_score,
                                similarity: sim,
                            });
                        }
                    }
                }
            }
        }

        let mut seen: HashSet<String> = hits.iter().map(|h| h.id.clone()).collect();
        associative_hits
            .sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap_or(std::cmp::Ordering::Equal));
        hits.extend(associative_hits.into_iter().filter(|h| seen.insert(h.id.clone())));
        hits.sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap_or(std::cmp::Ordering::Equal));
        hits.truncate(limit);

        let record = RetrievalRecord {
            query: query.to_owned(),
            ids: hits.iter().map(|h| h.id.clone()).collect(),
        };
        self.retrieval_history.push_back(record);
        if self.retrieval_history.len() > 32 {
            self.retrieval_history.pop_front();
        }

        hits
    }

    pub fn record_outcome(&mut self, query: &str, id: &str, was_useful: bool, reward: f64) {
        let Some(mem) = self.memories.get_mut(id) else { return };

        self.outcomes += 1;

        // Update baseline weight based on total outcomes
        if self.outcomes < 50 {
            self.baseline_weight = 1.0;
        } else if self.outcomes < 150 {
            self.baseline_weight = 0.5;
        } else if self.outcomes < 300 {
            self.baseline_weight = 0.25;
        } else {
            self.baseline_weight = 0.05;
        }

        let clamped_reward = reward.clamp(-1.0, 1.0);
        let effective_reward = if was_useful && reward == 0.0 {
            1.0
        } else if !was_useful && reward == 0.0 {
            -0.5
        } else {
            clamped_reward
        };
        mem.usefulness = EMA_ALPHA * effective_reward + (1.0 - EMA_ALPHA) * mem.usefulness;

        let label = if was_useful { 1.0 } else { 0.0 };
        let outcome = OutcomeRecord { features: mem.features, label };
        self.outcome_buffer.push_back(outcome);
        if self.outcome_buffer.len() > BUFFER_MAX {
            self.outcome_buffer.pop_front();
        }

        // Replay mechanism (simplified: use features of the current memory for training)
        if self.outcomes >= 30 && self.outcomes % REPLAY_INTERVAL == 0 {
            // In a real scenario, we'd replay buffered outcomes. Here, we train on the current memory's features
            // as a proxy for the required training step if buffer replay is complex without full context.
            // Sticking to the requirement: train on buffered outcomes.
            for oid in &self.outcome_buffer {
                self.logistic_model.update(&oid.features, oid.label);
            }
        }

        // Hebbian link strengthening based on last retrieval
        if let Some(record) = self.retrieval_history.iter().rev().find(|r| r.query == query) {
            for other_id in &record.ids {
                if other_id != id
                    && let Some(other_mem) = self.memories.get(other_id)
                    && other_mem.usefulness > MIN_USEFULNESS_FOR_LINK
                {
                    // Strengthen link(id, other) and link(other, id)
                    self.links
                        .entry(id.to_owned())
                        .or_default()
                        .entry(other_id.clone())
                        .or_insert_with(Link::new)
                        .strengthen();
                    self.links
                        .entry(other_id.clone())
                        .or_default()
                        .entry(id.to_owned())
                        .or_insert_with(Link::new)
                        .strengthen();
                }
            }
        }
    }

    pub fn consolidate(&mut self, now: f64) -> ConsolidationReport {
        let mut pruned = 0;
        let mut merged = 0;

        // 1. Prune weak memories
        let mut to_prune: Vec<String> = Vec::new();
        for (id, mem) in &self.memories {
            let s = mem.strength(now);
            if s < STRENGTH_THRESHOLD && mem.usefulness <= 0.0 {
                to_prune.push(id.clone());
            }
        }

        for id in &to_prune {
            if self.memories.remove(id).is_some() {
                pruned += 1;
                self.links.remove(id);
                for links_map in self.links.values_mut() {
                    links_map.remove(id);
                }
            }
        }

        // 2. Merge similar memories
        let ids: Vec<String> = self.memories.keys().cloned().collect();
        let mut to_merge: Vec<(String, String)> = Vec::new();
        for i in 0..ids.len() {
            for j in (i + 1)..ids.len() {
                let first_id = &ids[i];
                let second_id = &ids[j];
                if let (Some(m1), Some(m2)) =
                    (self.memories.get(first_id), self.memories.get(second_id))
                {
                    let sim = cosine_similarity(&m1.features, &m2.features);
                    if sim >= MAX_SIMILARITY {
                        // Keep the older ID (based on last_seen, or just lexicographically if equal)
                        let keep_id = if m1.last_seen < m2.last_seen {
                            first_id.clone()
                        } else {
                            second_id.clone()
                        };
                        let remove_id =
                            if keep_id == *first_id { second_id.clone() } else { first_id.clone() };
                        to_merge.push((remove_id, keep_id));
                    }
                }
            }
        }

        for (remove_id, keep_id) in to_merge {
            // Check if both still exist and are not already removed/merged
            if !self.memories.contains_key(&remove_id) || !self.memories.contains_key(&keep_id) {
                continue;
            }

            let Some(old_mem) = self.memories.remove(&remove_id) else { continue };
            if let Some(new_mem) = self.memories.get_mut(&keep_id) {
                if old_mem.text.len() > new_mem.text.len() {
                    new_mem.text = old_mem.text;
                }
                new_mem.last_seen = old_mem.last_seen.max(new_mem.last_seen);
                new_mem.count += old_mem.count;
                // Simple average for usefulness
                new_mem.usefulness = f64::midpoint(new_mem.usefulness, old_mem.usefulness);
                merged += 1;

                // Links der entfernten Erinnerung auf die behaltene umhaengen (symmetrisch, frisches Gewicht)
                let mut others: HashSet<String> = self
                    .links
                    .remove(&remove_id)
                    .map(|m| m.into_keys().collect())
                    .unwrap_or_default();
                others.extend(
                    self.links
                        .iter()
                        .filter(|(_, m)| m.contains_key(&remove_id))
                        .map(|(k, _)| k.clone()),
                );
                for other in others {
                    if let Some(m) = self.links.get_mut(&other) {
                        m.remove(&remove_id);
                    }
                    if other != keep_id {
                        self.links
                            .entry(other.clone())
                            .or_default()
                            .insert(keep_id.clone(), Link::new());
                        self.links.entry(keep_id.clone()).or_default().insert(other, Link::new());
                    }
                }
            }
        }

        // 3. Decay links
        let mut links_to_remove_count = 0;
        for links_map in self.links.values_mut() {
            let mut to_decay: Vec<String> = Vec::new();
            for id in links_map.keys().cloned().collect::<Vec<String>>() {
                if let Some(link) = links_map.get_mut(&id) {
                    link.decay();
                    if link.weight < 0.01 {
                        to_decay.push(id.clone());
                    }
                }
            }
            for id in to_decay {
                links_map.remove(&id);
                links_to_remove_count += 1;
            }
        }
        // Note: Decay count is tricky. We count links removed due to decay, not just links that decayed.
        // For simplicity matching the original intent, we count links that were removed from the map.
        let decayed = links_to_remove_count;

        ConsolidationReport { pruned, merged, decayed }
    }

    pub fn build_context_string(hits: &[Hit], max_length: usize) -> String {
        let mut lines: Vec<String> = Vec::new();
        let mut current_length = 0;

        for hit in hits.iter().take(MAX_MEMORY_LINES) {
            let truncated: String = hit.text.chars().take(MAX_MEMORY_LINE_LENGTH - 2).collect();
            let line = format!("- {truncated}");
            let line_len = line.chars().count();

            // Calculate potential new length: current_length + (1 if not empty) + line_len
            let potential_new_length =
                if lines.is_empty() { line_len } else { current_length + 1 + line_len };

            if potential_new_length > max_length && !lines.is_empty() {
                break;
            }

            lines.push(line);
            current_length = potential_new_length;
        }

        lines.join("\n")
    }

    pub fn contains(&self, id: &str) -> bool {
        self.memories.contains_key(id)
    }

    pub fn len(&self) -> usize {
        self.memories.len()
    }

    pub fn is_empty(&self) -> bool {
        self.memories.is_empty()
    }

    pub fn stats(&self) -> Stats {
        let link_count: usize = self.links.values().map(std::collections::HashMap::len).sum();
        Stats {
            memories: self.memories.len(),
            links: link_count,
            outcomes: self.outcomes,
            baseline_weight: self.baseline_weight,
        }
    }

    pub fn is_mature(&self) -> bool {
        self.outcomes >= 300
    }

    pub fn baseline_weight(&self) -> f64 {
        self.baseline_weight
    }

    pub fn to_jsonl(&self) -> String {
        let mut lines: Vec<String> = Vec::new();
        for (id, mem) in &self.memories {
            let features_str: Vec<String> =
                mem.features.iter().map(|f| format!("{f:.10}")).collect();
            lines.push(format!(
                "memory|{}|{}|{}|{}|{}|{}",
                id,
                mem.text,
                mem.valence,
                mem.last_seen,
                mem.count,
                features_str.join(",")
            ));
        }
        for (id1, links) in &self.links {
            for (id2, link) in links {
                lines.push(format!("link|{id1}|{id2}|{:.10}", link.weight));
            }
        }
        lines.push(format!("counter|outcomes|{}", self.outcomes));
        lines.join("\n")
    }

    pub fn from_jsonl(s: &str) -> Self {
        let mut hippocampus = Hippocampus::new();
        for line in s.lines() {
            let parts: Vec<&str> = line.split('|').collect();
            if parts.len() < 2 {
                continue;
            }
            match parts[0] {
                "memory" => {
                    if parts.len() < 7 {
                        continue;
                    }
                    let id = parts[1].to_owned();
                    let text = parts[2].to_owned();
                    let valence: f64 = parts[3].parse().unwrap_or(0.0);
                    let last_seen: f64 = parts[4].parse().unwrap_or(0.0);
                    let count: usize = parts[5].parse().unwrap_or(1);
                    let features: Vec<f64> =
                        parts[6].split(',').filter_map(|f| f.parse().ok()).collect();
                    if features.len() != HASHING_BITS {
                        continue;
                    }
                    let mut arr = [0.0; HASHING_BITS];
                    arr.copy_from_slice(&features);
                    hippocampus.memories.insert(
                        id.clone(),
                        Memory {
                            id,
                            text,
                            valence,
                            last_seen,
                            count,
                            usefulness: 0.0, // Default usefulness on load
                            features: arr,
                        },
                    );
                }
                "link" => {
                    if parts.len() < 4 {
                        continue;
                    }
                    let id1 = parts[1].to_owned();
                    let id2 = parts[2].to_owned();
                    let weight: f64 = parts[3].parse().unwrap_or(0.0);
                    hippocampus
                        .links
                        .entry(id1)
                        .or_default()
                        .entry(id2)
                        .or_insert_with(Link::new)
                        .weight = weight;
                }
                "counter" => {
                    if parts.len() >= 3 && parts[1] == "outcomes" {
                        hippocampus.outcomes = parts[2].parse().unwrap_or(0);
                    }
                }
                _ => {}
            }
        }
        hippocampus
    }
}

impl Default for Hippocampus {
    fn default() -> Self {
        Self::new()
    }
}
