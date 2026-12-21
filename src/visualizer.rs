//! Lightweight projected 3D controller model for the telemetry page.
use gearvr_motion::orientation::Quaternion;
use gtk::prelude::*;
use gtk4 as gtk;
use std::{cell::RefCell, rc::Rc};

pub struct Visualizer {
    pub area: gtk::DrawingArea,
    target: Rc<RefCell<Quaternion>>,
}
fn rotate(q: Quaternion, p: [f64; 3]) -> [f64; 3] {
    let u = [q[1], q[2], q[3]];
    let cross = |a: [f64; 3], b: [f64; 3]| {
        [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
    };
    let t = cross(u, p).map(|v| 2. * v);
    let c = cross(u, t);
    std::array::from_fn(|i| p[i] + q[0] * t[i] + c[i])
}
impl Visualizer {
    pub fn new() -> Self {
        let area = gtk::DrawingArea::new();
        area.set_content_height(270);
        let target = Rc::new(RefCell::new([1., 0., 0., 0.]));
        let current = Rc::new(RefCell::new([1., 0., 0., 0.]));
        let draw = current.clone();
        area.set_draw_func(move |_, cr, width, height| {
            let q = *draw.borrow();
            let scale = (width as f64 * 0.33).min(height as f64 * 0.42);
            let project = |p: [f64; 3]| {
                let p = rotate(q, p);
                let perspective = 3.8 / (3.8 - p[2]).max(1.);
                (
                    width as f64 / 2. + p[0] * scale * perspective,
                    height as f64 / 2. - p[1] * scale * perspective,
                    p[2],
                )
            };
            // Ellipsoid shell, sorted back to front.
            let point = |lat: f64, lon: f64| {
                [
                    0.36 * lat.cos() * lon.cos(),
                    0.95 * lat.sin(),
                    0.26 * lat.cos() * lon.sin(),
                ]
            };
            let mut faces = Vec::new();
            for a in 0..12 {
                for b in 0..20 {
                    let lat = |i: usize| {
                        -std::f64::consts::FRAC_PI_2 + i as f64 * std::f64::consts::PI / 12.
                    };
                    let lon = |i: usize| i as f64 * std::f64::consts::TAU / 20.;
                    let corners = [(a, b), (a + 1, b), (a + 1, b + 1), (a, b + 1)]
                        .map(|(i, j)| project(point(lat(i), lon(j))));
                    let depth = corners.iter().map(|p| p.2).sum::<f64>() / 4.;
                    faces.push((depth, corners));
                }
            }
            faces.sort_by(|a, b| a.0.total_cmp(&b.0));
            for (depth, corners) in faces {
                cr.move_to(corners[0].0, corners[0].1);
                for p in &corners[1..] {
                    cr.line_to(p.0, p.1);
                }
                cr.close_path();
                let shade = (0.31 + depth * 0.35).clamp(0.12, 0.6);
                cr.set_source_rgb(shade * 0.75, shade * 0.9, shade * 1.15);
                let _ = cr.fill_preserve();
                cr.set_source_rgba(0.12, 0.16, 0.22, 0.35);
                cr.set_line_width(0.6);
                let _ = cr.stroke();
            }
            // Touch surface and buttons on the front face.
            for (cy, radius, color) in [
                (0.43, 0.25, (0.12, 0.2, 0.3)),
                (0.02, 0.065, (0.25, 0.65, 0.95)),
                (-0.18, 0.065, (0.25, 0.65, 0.95)),
            ] {
                let center = project([0., cy, 0.27]);
                let edge: Vec<_> = (0..=32)
                    .map(|i| {
                        let a = i as f64 * std::f64::consts::TAU / 32.;
                        project([radius * a.cos(), cy + radius * a.sin(), 0.27])
                    })
                    .collect();
                // Hide front details when the back is facing the viewer.
                if rotate(q, [0., 0., 1.])[2] > 0. && center.2.is_finite() {
                    cr.move_to(edge[0].0, edge[0].1);
                    for p in &edge[1..] {
                        cr.line_to(p.0, p.1);
                    }
                    cr.close_path();
                    cr.set_source_rgb(color.0, color.1, color.2);
                    let _ = cr.fill();
                }
            }
        });
        let goal = target.clone();
        area.add_tick_callback(move |area, _| {
            let mut current = current.borrow_mut();
            let target = *goal.borrow();
            let dot: f64 = current.iter().zip(target).map(|(a, b)| a * b).sum();
            let sign = if dot < 0. { -1. } else { 1. };
            let next: Quaternion =
                std::array::from_fn(|i| current[i] + (target[i] * sign - current[i]) * 0.35);
            let norm = next.iter().map(|v| v * v).sum::<f64>().sqrt();
            let next = next.map(|v| v / norm);
            if current
                .iter()
                .zip(next)
                .any(|(a, b)| (a - b).abs() > 0.0001)
            {
                *current = next;
                area.queue_draw();
            }
            gtk::glib::ControlFlow::Continue
        });
        Self { area, target }
    }
    pub fn set(&self, q: Quaternion) {
        *self.target.borrow_mut() = q;
    }
}
