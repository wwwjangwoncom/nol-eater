use std::collections::HashMap;
#[derive(Default)]
pub struct Nodes(HashMap<String, fn(i64) -> i64>);
impl Nodes {
    pub fn register(&mut self, name: &str, f: fn(i64) -> i64) {
        assert!(!self.0.contains_key(name));
        self.0.insert(name.to_string(), f);
    }
    pub fn run(&self, name: &str, v: i64) -> i64 {
        self.0[name](v)
    }
}
