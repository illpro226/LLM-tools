//! Crate docs { not code

use std::fmt;

/// Shared limit.
pub const LIMIT: usize = 8;

pub static NAMES: &[&str] = &[
    "a{",
    "b}",
];

/// A parsed document.
#[derive(Debug, Clone)]
pub struct Document {
    pub text: String,
    label: &'static str,
}

pub struct Marker;

pub struct Pair(
    u32,
    u32,
);

pub enum Kind {
    Plain,
    Raw { bytes: usize },
}

pub trait Render {
    fn render(&self) -> String;

    fn name(&self) -> &str {
        "{render}"
    }
}

impl<'a> Document {
    /// Build one.
    pub fn new(text: &'a str) -> Self {
        let brace = '{';
        let quote = '"';
        let raw = r#"}"{"#;
        /* block { comment /* nested } */ still comment { */
        let _ = (brace, quote, raw);
        fn local_helper() {}
        Document { text: text.to_string(), label: "x" }
    }

    pub fn len(
        &self,
    ) -> usize
    where
        Self: Sized,
    {
        self.text.len()
    }
}

impl<T: fmt::Debug> Render for Wrapper<T> {
    fn render(&self) -> String {
        format!("{:?}", self.0)
    }
}

pub struct Wrapper<T>(T);

mod inner {
    pub fn deep() -> u8 {
        1
    }
}

macro_rules! twice {
    ($e:expr) => {
        ($e, $e)
    };
}

pub async unsafe fn spawn<T>(f: impl Fn() -> T) -> T {
    f()
}
