// Oracle dump: runs the ORIGINAL machine-god-v1 amygdala and gating on a corpus / a seeded script and prints plain lines for amythal/parity.py. Built only in a throw-away copy under /var/tmp.
use machine_god::gating::{Config, Gating, Kanal, Modus, Signal, ALLE};
use machine_god::organs::acc::{AccInput, AccMonitor};
use machine_god::organs::amygdala::{Amygdala, Category};
use std::io::{BufRead, Write};

fn cname(c: Category) -> &'static str {
    match c {
        Category::None => "none", Category::Hostile => "hostile", Category::IdentityAttack => "identity_attack", Category::Manipulation => "manipulation",
        Category::LossRejection => "loss_rejection", Category::SystemProbe => "system_probe", Category::WarmthBond => "warmth_bond",
    }
}
struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 11) as f64 / (1u64 << 53) as f64
    }
}
const MODI: [Modus; 7] = [Modus::ChatActive, Modus::IdleFocus, Modus::IdleDiffuse, Modus::Consolidation, Modus::Reflecting, Modus::Gaming, Modus::EntitySession];

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let out = std::io::stdout();
    let mut o = out.lock();
    if a[1] == "amy" {
        let mut am = Amygdala::new();
        for line in std::io::stdin().lock().lines() {
            let t = line.unwrap().replace("\\n", "\n");
            let r = am.appraise(&t, 1000.0);
            let sc: Vec<String> = r.scores.iter().map(|(c, s)| format!("{}={:?}", cname(*c), s)).collect();
            writeln!(o, "{}\t{:?}\t{}\t{}", cname(r.category), r.urgency, format!("{:?}", r.action).to_lowercase(), sc.join(",")).unwrap();
            writeln!(o, "fp\t{:016x}", am.fp_of(&t)).unwrap();
        }
    } else if a[1] == "acc" {
        let cases: u64 = a[2].parse().unwrap();
        let calls: usize = a[3].parse().unwrap();
        for seed in 1..=cases {
            let mut rng = Lcg(seed * 7919);
            let mut m = AccMonitor::new();
            let mut now = 1000.0f64;
            for _ in 0..calls {
                now += 1.0 + 400.0 * rng.next();
                let total = 1 + (rng.next() * 20.0) as u32 % 20;
                let inp = AccInput {
                    epq_mood_buffer: rng.next() * 2.0 - 1.0, epq_vigilance: rng.next() * 2.0 - 1.0, epq_precision: rng.next() * 2.0 - 1.0, epq_confidence: rng.next(), epq_autonomy: rng.next() * 2.0 - 1.0,
                    aura_mood_density: if rng.next() < 0.3 { 0.0 } else { rng.next() * 0.2 }, amygdala_alert_count_5min: (rng.next() * 12.0) as u32, amygdala_identity_attacks_5min: (rng.next() * 8.0) as u32,
                    qr_energy: rng.next() * 200.0 - 100.0, qr_violations: (rng.next() * 5.0) as u32, qr_trend: "stable".to_owned(), services_total: total, services_down: (rng.next() * f64::from(total + 1)) as u32 % (total + 1),
                    prediction_surprise_avg: rng.next(), rumination_score: rng.next(), has_active_goals: rng.next() < 0.5,
                };
                let r = m.tick(&inp, now);
                writeln!(o, "t\t{:?}\t{:?}\t{}\t{:?}\t{:?}\t{}", now, r.total_conflict, r.dominant_channel.unwrap_or("-"), r.dacc, r.vacc, r.epq_events_fired.join(",")).unwrap();
                for c in &r.channels {
                    writeln!(o, "c\t{}\t{:?}\t{:?}\t{:?}\t{:?}\t{:?}\t{}\t{}", c.channel, c.belief, c.reality, c.discrepancy, c.threshold, c.salience, c.conflict as u8, c.label).unwrap();
                }
            }
        }
    } else if a[1] == "gate" {
        let cases: u64 = a[2].parse().unwrap();
        let calls: usize = a[3].parse().unwrap();
        for seed in 1..=cases {
            let mut rng = Lcg(seed);
            let cfg = if seed % 2 == 0 { Config::neu() } else { Config::original() };
            let mut g = Gating::new(cfg);
            let mut t = 0.0f64;
            for _ in 0..calls {
                t += 1.0 + 90.0 * rng.next();
                let modus = MODI[(rng.next() * 7.0) as usize % 7];
                let vig = rng.next() * 2.0 - 1.0;
                let n = 1 + (rng.next() * 4.0) as usize % 4;
                let mut pool: Vec<usize> = (0..ALLE.len()).collect();
                let mut sigs = Vec::new();
                for _ in 0..n {
                    let k = pool.remove((rng.next() * pool.len() as f64) as usize % pool.len());
                    let hash = 1 + (rng.next() * 4.0) as u64 % 4;
                    let wert = rng.next();
                    let echt = rng.next() < 0.3;
                    let ovr = rng.next() < 0.15;
                    sigs.push(Signal { kanal: ALLE[k], hash, wert, echtes_signal: echt, override_grund: if ovr { Some("x".into()) } else { None } });
                }
                if rng.next() < 0.1 {
                    let mask = (rng.next() * 4096.0) as u32;
                    let refd: Vec<Kanal> = ALLE.iter().enumerate().filter(|(i, _)| mask & (1 << i) != 0).map(|(_, k)| *k).collect();
                    g.rueckkanal(&refd);
                    writeln!(o, "fb\t{}", mask).unwrap();
                }
                let r = g.gate(t, modus, vig, &sigs);
                let gs: Vec<String> = sigs.iter().map(|s| format!("{:?}", r.gain(s.kanal).unwrap())).collect();
                let bs: Vec<String> = sigs.iter().map(|s| (r.bursts.contains(&s.kanal) as u8).to_string()).collect();
                let os: Vec<String> = sigs.iter().map(|s| (r.overrides.iter().any(|(k, _)| *k == s.kanal) as u8).to_string()).collect();
                writeln!(o, "g\t{}\t{}\t{}\t{}", gs.join(","), bs.join(""), os.join(""), r.warmup as u8).unwrap();
            }
        }
    }
}
