//! Rolling notification timing, measured at receipt by the daemon.
use serde::Serialize;
use std::collections::VecDeque;

#[derive(Default)]
pub struct Timing {
    previous_us: Option<u64>,
    intervals: VecDeque<u64>,
}
#[derive(Serialize)]
pub struct Summary {
    pub intervals: usize,
    pub packets_per_second: f64,
    pub jitter_ms: f64,
    pub max_interval_ms: f64,
    pub long_gaps: usize,
}
impl Timing {
    pub fn record(&mut self, now_us: u64) {
        if let Some(prev) = self.previous_us {
            if now_us > prev {
                if self.intervals.len() == 128 {
                    self.intervals.pop_front();
                }
                self.intervals.push_back(now_us - prev);
            }
        }
        self.previous_us = Some(now_us);
    }
    pub fn reset(&mut self) {
        *self = Self::default();
    }
    pub fn summary(&self) -> Summary {
        let n = self.intervals.len();
        let mean = if n > 0 {
            self.intervals.iter().sum::<u64>() as f64 / n as f64
        } else {
            0.
        };
        let variance = if n > 0 {
            self.intervals
                .iter()
                .map(|&v| (v as f64 - mean).powi(2))
                .sum::<f64>()
                / n as f64
        } else {
            0.
        };
        let mut sorted: Vec<_> = self.intervals.iter().copied().collect();
        sorted.sort_unstable();
        let median = if n == 0 {
            0.
        } else if n.is_multiple_of(2) {
            (sorted[n / 2 - 1] as f64 + sorted[n / 2] as f64) / 2.
        } else {
            sorted[n / 2] as f64
        };
        Summary {
            intervals: n,
            packets_per_second: if mean > 0. { 1_000_000. / mean } else { 0. },
            jitter_ms: variance.sqrt() / 1000.,
            max_interval_ms: self.intervals.iter().copied().max().unwrap_or(0) as f64 / 1000.,
            long_gaps: self
                .intervals
                .iter()
                .filter(|&&v| v as f64 > median * 2.)
                .count(),
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rolling_rate_and_reset() {
        let mut t = Timing::default();
        for i in 0..150 {
            t.record(i * 10000);
        }
        let s = t.summary();
        assert_eq!(s.intervals, 128);
        assert_eq!(s.packets_per_second, 100.);
        assert_eq!(s.jitter_ms, 0.);
        t.reset();
        assert_eq!(t.summary().intervals, 0);
    }
    #[test]
    fn detects_long_gap() {
        let mut t = Timing::default();
        for v in [0, 10000, 20000, 60000] {
            t.record(v);
        }
        assert_eq!(t.summary().long_gaps, 1);
        assert_eq!(t.summary().max_interval_ms, 40.);
    }
}
