use crate::input::{Packet, BUTTONS};
use serde_json::{json, Value};

pub fn initial() -> Value {
    json!({"session":std::process::id(),"epoch":0,"packets":0,"samples":0,"buttons":{},"buttons_down":[],
        "touch":null,"touch_moves":0,"gyro_sum":[0,0,0],"gyro_squared":[0,0,0]})
}
pub fn record(d: &mut Value, p: &Packet) {
    d["packets"] = json!(d["packets"].as_u64().unwrap_or(0) + 1);
    for name in &p.buttons {
        if !d["buttons_down"]
            .as_array()
            .is_some_and(|a| a.iter().any(|v| v.as_str() == Some(name)))
        {
            let count = d["buttons"][name].as_u64().unwrap_or(0);
            d["buttons"][name] = json!(count + 1);
        }
    }
    d["buttons_down"] = json!(p.buttons);
    let touch = json!(p.touch);
    if !d["touch"].is_null() && !touch.is_null() && d["touch"] != touch {
        d["touch_moves"] = json!(d["touch_moves"].as_u64().unwrap_or(0) + 1);
    }
    d["touch"] = touch;
    for sample in &p.imu {
        d["samples"] = json!(d["samples"].as_u64().unwrap_or(0) + 1);
        for i in 0..3 {
            let n = sample.gyro[i] as i64;
            d["gyro_sum"][i] = json!(d["gyro_sum"][i].as_i64().unwrap_or(0) + n);
            d["gyro_squared"][i] = json!(d["gyro_squared"][i].as_i64().unwrap_or(0) + n * n);
        }
    }
}
pub fn disconnect(d: &mut Value) {
    d["epoch"] = json!(d["epoch"].as_u64().unwrap_or(0) + 1);
    d["buttons_down"] = json!([]);
    d["touch"] = Value::Null;
}
pub fn checks(base: &Value, current: &Value) -> Option<Value> {
    if base["session"] != current["session"] || base["epoch"] != current["epoch"] {
        return None;
    }
    let delta = |key: &str| {
        current[key]
            .as_u64()
            .unwrap_or(0)
            .saturating_sub(base[key].as_u64().unwrap_or(0))
    };
    let samples = delta("samples");
    let buttons: Vec<_> = BUTTONS
        .into_iter()
        .filter(|name| {
            current["buttons"][name].as_u64().unwrap_or(0)
                > base["buttons"][name].as_u64().unwrap_or(0)
        })
        .collect();
    let sigma = (0..3)
        .map(|i| {
            if samples == 0 {
                return 0.;
            }
            let diff = |key: &str| {
                (current[key][i].as_i64().unwrap_or(0) - base[key][i].as_i64().unwrap_or(0)) as f64
            };
            let mean = diff("gyro_sum") / samples as f64;
            (diff("gyro_squared") / samples as f64 - mean * mean)
                .max(0.)
                .sqrt()
        })
        .fold(0.0_f64, f64::max);
    Some(
        json!({"stream":delta("packets") >= 10 && samples >= 30, "buttons":buttons,
        "touchpad":delta("touch_moves") >= 10,"gyro":sigma >= 25.,"gyro_sigma":sigma}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn counts_edges_and_interrupts_on_disconnect() {
        let mut d = initial();
        let base = d.clone();
        let p = Packet {
            imu: vec![],
            mag: [0; 3],
            touch: Some([1, 2]),
            buttons: vec!["trigger".into()],
        };
        record(&mut d, &p);
        record(&mut d, &p);
        assert_eq!(d["buttons"]["trigger"], 1);
        assert_eq!(checks(&base, &d).unwrap()["buttons"], json!(["trigger"]));
        disconnect(&mut d);
        assert!(checks(&base, &d).is_none());
        record(&mut d, &p);
        assert_eq!(d["buttons"]["trigger"], 2);
    }
}
