// Copyright 2026 Rattle Foundation contributors
// SPDX-License-Identifier: Apache-2.0

//! Each macro works in a file that imports the one-argument `std::io::Result`.
//! `upload_fn!` has the same import in its own tests.

use crate::{download, Download, Error, Events, Form, HttpTransport, Socket, Subscription, Transport};
use std::io::{empty, Result};

/// The two-argument `Result`, which the import hides.
type Answer<T, E = Error<String>> = std::result::Result<T, E>;

/// Uses the import, as such a file would.
fn nothing() -> Result<()> {
    Ok(())
}

crate::server_fn! {
    fn double(n: u32) -> Result<u32, String> { Ok(n * 2) }
}
crate::stream_fn! {
    fn count(last: u32) -> Result<Events<u32>, String> { Ok(Events::new((1..=last).map(|n| Ok((n.to_string(), n))))) }
}
crate::download_fn! {
    fn file() -> Result<Download, String> { Ok(Download::new(empty())) }
}
crate::form_fn! {
    fn greet(form: Form) -> Result<String, String> { Ok(form.get("name").unwrap_or("you").to_string()) }
}
crate::socket_fn! {
    fn close(socket: Socket<String, String>) { drop(socket) }
}

#[test]
fn a_local_result_does_not_reach_the_signatures_of_a_macro() {
    nothing().unwrap();
    let _: fn(&dyn Transport, u32) -> Answer<u32> = double::call;
    let _: for<'a> fn(&'a dyn Transport, u32) -> Subscription<'a, u32, String> = count::subscribe;
    let _: fn(&dyn Transport) -> Answer<download::Reader> = file::open;
    let _: fn(&dyn Transport, &Form) -> Answer<String> = greet::submit;
    let _: fn(&HttpTransport) -> Answer<Socket<String, String>, String> = close::connect;
    let _: fn() -> String = greet::action;
    let _ = [double::route, count::route, file::route, greet::route, close::route];
}
