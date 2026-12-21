use std::{env, path::PathBuf, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=openvr/driver.cpp");
    println!("cargo:rerun-if-changed=vendor/openvr/openvr_driver.h");
    if env::var_os("CARGO_FEATURE_OPENVR_DRIVER").is_none() {
        return;
    }
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let object = out.join("driver.o");
    let archive = out.join("libgearvr_driver.a");
    let compiled = Command::new("c++")
        .args([
            "-std=c++17",
            "-fPIC",
            "-O2",
            "-Ivendor/openvr",
            "-c",
            "openvr/driver.cpp",
            "-o",
        ])
        .arg(&object)
        .status()
        .expect("OpenVR driver requires a C++ compiler");
    assert!(compiled.success(), "OpenVR C++ compilation failed");
    let archived = Command::new("ar")
        .arg("crs")
        .arg(&archive)
        .arg(&object)
        .status()
        .expect("OpenVR driver requires ar");
    assert!(archived.success(), "OpenVR archive failed");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=gearvr_driver");
    println!("cargo:rustc-link-lib=dylib=stdc++");
}
