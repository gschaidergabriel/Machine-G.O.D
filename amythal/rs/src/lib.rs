// SPDX-License-Identifier: Apache-2.0
//! amythal: hot paths of the Machine God amygdala and thalamus, std only.
//! C ABI for Python ctypes (no pip needed in the guest): every function is panic-free on valid pointers and returns a negative code on bad arguments.
//!   amy_scan   : stage-1 lexicon scan + fingerprint of a text (identical to mgd_amygdala.Amygdala._stage1 / fingerprint)
//!   thal_*     : the workspace thalamus gate (identical to the v1 gating.rs, which is also what mgd_thalamus_gate.py ports)
pub mod gating;
pub mod lex;
pub mod scan;

use gating::{Config, Gating, Kanal, Modus, Signal, ALLE};

const MODI: [Modus; 7] = [Modus::ChatActive, Modus::IdleFocus, Modus::IdleDiffuse, Modus::Consolidation, Modus::Reflecting, Modus::Gaming, Modus::EntitySession];

#[no_mangle]
pub extern "C" fn amy_version() -> u32 {
    0x0001_0000
}

/// out_scores: 10 doubles, out_fp: 1 u64. signal != 0 selects the signal lexicon (v1 lexicon + outage/security/urgent words).
///
/// # Safety
/// `text` must point to `len` readable bytes (or `len` == 0); `out_scores` to 10 doubles; `out_fp` to one u64.
#[no_mangle]
pub unsafe extern "C" fn amy_scan(text: *const u8, len: usize, signal: i32, out_scores: *mut f64, out_fp: *mut u64) -> i32 {
    if out_scores.is_null() || out_fp.is_null() || (text.is_null() && len > 0) {
        return -1;
    }
    let bytes: &[u8] = if len == 0 { &[] } else { std::slice::from_raw_parts(text, len) };
    let s = String::from_utf8_lossy(bytes);
    let (sc, fp) = scan::scan(&s, signal != 0);
    std::ptr::copy_nonoverlapping(sc.as_ptr(), out_scores, scan::NCAT);
    *out_fp = fp;
    0
}

#[no_mangle]
pub extern "C" fn thal_new(flags: u32) -> *mut Gating {
    Box::into_raw(Box::new(Gating::new(Config { erholung: flags & 1 != 0, burst_streng: flags & 2 != 0 })))
}

/// # Safety
/// `h` must come from `thal_new` and not be used afterwards.
#[no_mangle]
pub unsafe extern "C" fn thal_free(h: *mut Gating) {
    if !h.is_null() {
        drop(Box::from_raw(h));
    }
}

/// One gate call over n signals. kanal: channel index (order of gating::ALLE), flags per signal: bit0 echtes_signal, bit1 has override reason.
/// out_gain[n]; out_flags[n]: bit0 burst, bit1 override fired. Returns 1 while warming up, 0 otherwise, <0 on bad arguments.
///
/// # Safety
/// All array pointers must be valid for n elements.
#[no_mangle]
#[allow(clippy::too_many_arguments)]
pub unsafe extern "C" fn thal_gate(h: *mut Gating, now: f64, modus: i32, vigilanz: f64, n: usize, kanal: *const u8, hash: *const u64, wert: *const f64, flags: *const u8, out_gain: *mut f64, out_flags: *mut u8) -> i32 {
    if h.is_null() || modus < 0 || modus as usize >= MODI.len() || (n > 0 && (kanal.is_null() || hash.is_null() || wert.is_null() || flags.is_null() || out_gain.is_null() || out_flags.is_null())) {
        return -1;
    }
    let g = &mut *h;
    let mut sigs = Vec::with_capacity(n);
    for i in 0..n {
        let k = *kanal.add(i) as usize;
        if k >= ALLE.len() {
            return -2;
        }
        let f = *flags.add(i);
        sigs.push(Signal { kanal: ALLE[k], hash: *hash.add(i), wert: *wert.add(i), echtes_signal: f & 1 != 0, override_grund: if f & 2 != 0 { Some(String::new()) } else { None } });
    }
    let r = g.gate(now, MODI[modus as usize], vigilanz, &sigs);
    for i in 0..n {
        *out_gain.add(i) = r.gain(sigs[i].kanal).unwrap_or(0.0);
        let mut fl = 0u8;
        if r.bursts.contains(&sigs[i].kanal) {
            fl |= 1;
        }
        if r.overrides.iter().any(|(k, _)| *k == sigs[i].kanal) {
            fl |= 2;
        }
        *out_flags.add(i) = fl;
    }
    i32::from(r.warmup)
}

/// Top-down feedback: bit k of `mask` = channel k was referenced in the answer.
///
/// # Safety
/// `h` must come from `thal_new`.
#[no_mangle]
pub unsafe extern "C" fn thal_rueckkanal(h: *mut Gating, mask: u32) -> i32 {
    if h.is_null() {
        return -1;
    }
    let refd: Vec<Kanal> = ALLE.iter().enumerate().filter(|(i, _)| mask & (1 << i) != 0).map(|(_, k)| *k).collect();
    (*h).rueckkanal(&refd);
    0
}

/// # Safety
/// `h` must come from `thal_new`.
#[no_mangle]
pub unsafe extern "C" fn thal_habit(h: *mut Gating, kanal: i32) -> f64 {
    if h.is_null() || kanal < 0 || kanal as usize >= ALLE.len() {
        return -1.0;
    }
    (*h).habituierung(ALLE[kanal as usize])
}

/// # Safety
/// `h` must come from `thal_new`.
#[no_mangle]
pub unsafe extern "C" fn thal_feedback(h: *mut Gating, kanal: i32) -> f64 {
    if h.is_null() || kanal < 0 || kanal as usize >= ALLE.len() {
        return -1.0;
    }
    (*h).feedback_bias(ALLE[kanal as usize])
}

/// Digest of the generated tables (NUL terminated, static). The Python loader refuses a library whose tables differ from its own.
#[no_mangle]
pub extern "C" fn amy_table_digest() -> *const u8 {
    static D: std::sync::OnceLock<std::ffi::CString> = std::sync::OnceLock::new();
    D.get_or_init(|| std::ffi::CString::new(lex::TABLE_DIGEST).unwrap_or_default()).as_ptr().cast()
}
