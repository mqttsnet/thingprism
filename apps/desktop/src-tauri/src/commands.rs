/// Every command that the pages of the bundled server may call, by the part of the shell it belongs to.
/// `build.rs` includes this file and makes a permission of each (`allow-update-state` for `update_state`);
/// `grants.rs` gives them to the main window and to nothing else, except for the row `surface`: that is all the
/// board and the glance may call, and only they. A new command stands here, in its part's row, and in
/// `generate_handler!` in main.rs.
pub const COMMANDS: &[(&str, &[&str])] = &[
    (
        "updates",
        &["update_state", "update_check", "update_download", "update_install"],
    ),
    (
        "notices",
        &[
            "notice_permission",
            "notice_request",
            "notice_show",
            "notice_close",
            "notice_clicked",
            "notice_settings",
            "idle_seconds",
        ],
    ),
    ("window", &["window_show", "window_look", "window_let_in"]),
    ("links", &["link_take"]),
    ("lock", &["lock_get", "lock_set", "lock_open"]),
    ("autostart", &["autostart_get", "autostart_set"]),
    ("tray", &["tray_get", "tray_set", "tray_fill"]),
    ("board", &["board_state", "board_fill"]),
    (
        "surface",
        &["board_ready", "board_shape", "board_drag", "board_over", "board_do"],
    ),
    ("identity", &["identity_available", "identity_confirm"]),
    ("folder", &["pick_folder"]),
    (
        "views",
        &[
            "web_view_support",
            "web_view_open",
            "web_view_bounds",
            "web_view_show",
            "web_view_hide",
            "web_view_close",
            "web_view_go",
            "web_view_zoom",
            "web_view_detach",
            "web_view_attach",
        ],
    ),
];
