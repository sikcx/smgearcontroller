use gearvr_motion::{Motion, Settings};
use std::{env, fs, hint::black_box, time::Instant};

fn peak_kib() -> u64 {
    fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|text| {
            text.lines()
                .find(|line| line.starts_with("VmHWM:"))
                .and_then(|line| line.split_whitespace().nth(1))
                .and_then(|n| n.parse().ok())
        })
        .unwrap_or(0)
}

fn run() -> Result<(), String> {
    let args: Vec<_> = env::args().collect();
    if args.len() != 4 {
        return Err("usage: gearvr-motion <fixture> <iterations> <bench|trace>".into());
    }
    let iterations: usize = args[2].parse().map_err(|_| "invalid iterations")?;
    if iterations == 0 || !matches!(args[3].as_str(), "bench" | "trace") {
        return Err("invalid arguments".into());
    }
    let text = fs::read_to_string(&args[1]).map_err(|e| e.to_string())?;
    let mut packets = Vec::new();
    for line in text.lines() {
        let mut packet = Vec::new();
        for sample in line.split(';') {
            let values: Vec<_> = sample.split(',').collect();
            if values.len() != 4 {
                return Err("invalid fixture sample".into());
            }
            packet.push((
                values[0].parse::<u32>().map_err(|_| "invalid tick")?,
                [
                    values[1].parse::<i16>().map_err(|_| "invalid x")?,
                    values[2].parse::<i16>().map_err(|_| "invalid y")?,
                    values[3].parse::<i16>().map_err(|_| "invalid z")?,
                ],
            ));
        }
        packets.push(packet);
    }
    if packets.is_empty() {
        return Err("empty fixture".into());
    }
    let settings = Settings::default();
    let start = Instant::now();
    let mut checksum: i64 = 0;
    for _ in 0..iterations {
        let mut motion = Motion::default();
        for packet in &packets {
            let [x, y] = motion.update(black_box(packet), black_box(&settings));
            checksum = checksum.wrapping_add(x as i64 * 31 + y as i64);
            if args[3] == "trace" {
                println!("{x},{y}");
            }
        }
    }
    let elapsed = start.elapsed().as_nanos();
    if args[3] == "bench" {
        println!(
            r#"{{"elapsed_ns":{elapsed},"packets":{},"checksum":{checksum},"peak_rss_kib":{}}}"#,
            packets.len() * iterations,
            peak_kib()
        );
    }
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(1);
    }
}
