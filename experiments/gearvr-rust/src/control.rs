fn main() {
    use gearvr_motion::runtime;
    let args: Vec<_> = std::env::args().collect();
    let action = args.get(1).cloned().unwrap_or_default();
    let name = args.get(2).map(String::as_str).unwrap_or("");
    let result = if action == "profiles" {
        runtime::profiles().map(|p| p.keys().cloned().collect::<Vec<_>>().join("\n"))
    } else if action == "profile-save" {
        runtime::load()
            .and_then(|c| runtime::save_profile(name, &c))
            .map(|_| "Profile saved".into())
    } else if action == "profile-load" {
        runtime::load_profile(name)
            .and_then(|c| runtime::save(&c))
            .map(|_| "Profile loaded; restart daemon and UI".into())
    } else if action == "import-legacy" {
        gearvr_motion::runtime::import_legacy()
            .and_then(|cfg| gearvr_motion::runtime::save(&cfg))
            .map(|_| "Imported legacy settings into Rust configuration".into())
    } else if action == "status" {
        Ok(gearvr_motion::runtime::status()
            .map(|s| s.to_string())
            .unwrap_or_else(|| "Daemon unavailable".into()))
    } else {
        gearvr_motion::runtime::control(&action)
    };
    match result {
        Ok(message) => println!("{message}"),
        Err(error) => {
            eprintln!("{error}");
            std::process::exit(1);
        }
    }
}
