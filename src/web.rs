use axum::{
    extract::State,
    http::StatusCode,
    response::Html,
    routing::{get, post},
    Json, Router,
};
use gearvr_motion::{input::Config, runtime};
use serde_json::{json, Value};

async fn index() -> Html<&'static str> {
    Html(include_str!("dashboard.html"))
}
async fn status() -> Json<Value> {
    Json(runtime::status().unwrap_or_else(|| json!({"state":"unavailable"})))
}
async fn settings() -> Result<Json<Config>, (StatusCode, String)> {
    runtime::load()
        .map(Json)
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e))
}
async fn save(Json(config): Json<Config>) -> Result<Json<Value>, (StatusCode, String)> {
    tokio::task::spawn_blocking(move || runtime::activate(&config))
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()))?
        .map(|message| Json(json!({"ok":true,"message":message})))
        .map_err(|e| (StatusCode::BAD_REQUEST, e))
}
async fn recorder() -> Result<Json<Value>, (StatusCode, String)> {
    proxy("GET", "/recorder").await
}
async fn record_action(
    axum::extract::Path(action): axum::extract::Path<String>,
) -> Result<Json<Value>, (StatusCode, String)> {
    match action.as_str() {
        "start" => proxy("POST", "/recorder/start").await,
        "stop" => proxy("POST", "/recorder/stop").await,
        "replay" => proxy("POST", "/recorder/replay").await,
        _ => Err((StatusCode::BAD_REQUEST, "Unknown recorder action".into())),
    }
}
async fn proxy(
    method: &'static str,
    path: &'static str,
) -> Result<Json<Value>, (StatusCode, String)> {
    tokio::task::spawn_blocking(move || runtime::request(method, path, None))
        .await
        .map_err(|e| (StatusCode::BAD_GATEWAY, e.to_string()))?
        .and_then(|s| serde_json::from_str(&s).map_err(|e| e.to_string()))
        .map(Json)
        .map_err(|e| (StatusCode::BAD_GATEWAY, e))
}
async fn logs() -> Result<String, (StatusCode, String)> {
    runtime::recent_log().map_err(|e| (StatusCode::NOT_FOUND, e))
}
async fn profiles() -> Result<Json<Value>, (StatusCode, String)> {
    runtime::profiles()
        .map(|p| Json(json!(p)))
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e))
}
async fn profile_save(Json(name): Json<String>) -> Result<Json<Value>, (StatusCode, String)> {
    runtime::load()
        .and_then(|cfg| runtime::save_profile(&name, &cfg))
        .map(|_| Json(json!({"ok":true})))
        .map_err(|e| (StatusCode::BAD_REQUEST, e))
}
async fn profile_load(Json(name): Json<String>) -> Result<Json<Value>, (StatusCode, String)> {
    tokio::task::spawn_blocking(move || {
        runtime::load_profile(&name).and_then(|cfg| runtime::activate(&cfg))
    })
    .await
    .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()))?
    .map(|message| Json(json!({"ok":true,"message":message})))
    .map_err(|e| (StatusCode::BAD_REQUEST, e))
}
async fn action(
    State(_): State<()>,
    axum::extract::Path(action): axum::extract::Path<String>,
) -> Result<Json<Value>, (StatusCode, String)> {
    tokio::task::spawn_blocking(move || runtime::control(&action))
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()))?
        .map(|m| Json(json!({"message":m})))
        .map_err(|e| (StatusCode::BAD_REQUEST, e))
}
#[tokio::main]
async fn main() -> std::io::Result<()> {
    let app = Router::new()
        .route("/", get(index))
        .route("/api/status", get(status))
        .route("/api/settings", get(settings).post(save))
        .route("/api/recorder", get(recorder))
        .route("/api/recorder/{action}", post(record_action))
        .route("/api/logs", get(logs))
        .route("/api/profiles", get(profiles))
        .route("/api/profiles/save", post(profile_save))
        .route("/api/profiles/load", post(profile_load))
        .route("/api/control/{action}", post(action));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:8766").await?;
    println!("Dashboard: http://127.0.0.1:8766");
    axum::serve(listener, app).await
}
