#[path="../src/launch_qa_aggregate.rs"] mod aggregate;
use serde_json::Value;
#[test] fn actual_rust_common_vectors(){
 let rows:Value=serde_json::from_str(include_str!("../../../../../fixtures/launch_qa_aggregate/vectors.json")).unwrap();
 let mut passed=0;for item in rows.as_array().unwrap(){let result=aggregate::run(&item["input"]);if item["expected"].is_null(){assert!(result.is_err(),"{}",item["name"]);}else{assert_eq!(result.unwrap(),item["expected"],"{}",item["name"]);}passed+=1;}
 println!("Rust QA aggregate common vectors: {passed}/{passed} PASS");
}
