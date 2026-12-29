use std::io::{self,BufRead};use std::collections::HashMap;
fn extract(t:&str,s:&str)->String{
 let spec:Vec<(&str,Vec<&str>)>=match t{
 "lead"=>vec![("intent",vec!["buy","sell"]),("machine",vec!["rolling_mill","press","slitter"]),("verified",vec!["0","1"])],
 "notice"=>vec![("action",vec!["buy","sell","award"]),("state",vec!["open","closed"]),("machine",vec!["rolling_mill","press"])],
 "mail"=>vec![("purpose",vec!["rfq","followup","spam","receipt"]),("machine",vec!["rolling_mill","press"]),("attachment",vec!["0","1"])],
 "quote"=>vec![("currency",vec!["USD","EUR"]),("qty",vec![]),("unit",vec![])],_=>return "HOLD".into()};
 if s.chars().count()>4096{return "HOLD".into()} let mut d=HashMap::new();
 for seg in s.split(';'){let p:Vec<_>=seg.split('=').collect();if p.len()!=2{return "HOLD".into()}let k=p[0].trim_matches(py_ws).to_ascii_lowercase();let v=p[1].trim_matches(py_ws);let opt=spec.iter().find(|x|x.0==k);
 if d.contains_key(&k)||opt.is_none(){return "HOLD".into()}let allowed=&opt.unwrap().1;
 let valid=if !allowed.is_empty(){allowed.contains(&v)}else{match v.parse::<u32>(){Ok(n) if n.to_string()==v=>if k=="qty"{(1..=9).contains(&n)}else{(1000..=9900).contains(&n)&&n%100==0},_=>false}};
 if !valid{return "HOLD".into()}d.insert(k,v);}
 if d.len()!=spec.len(){return "HOLD".into()}
 match t{"lead"=>if d["intent"]=="buy"&&d["machine"]=="rolling_mill"&&d["verified"]=="1"{"qualified".into()}else{"other".into()},"notice"=>if ["buy","sell"].contains(&d["action"])&&d["state"]=="open"&&d["machine"]=="rolling_mill"{d["action"].into()}else{"other".into()},"mail"=>if ["rfq","followup"].contains(&d["purpose"])&&d["machine"]=="rolling_mill"{"opportunity".into()}else{"other".into()},_=>format!("{}:{}",d["currency"],d["qty"].parse::<u32>().unwrap()*d["unit"].parse::<u32>().unwrap())}}
fn py_ws(c:char)->bool{c.is_whitespace()||('\u{1c}'..='\u{1f}').contains(&c)}
fn hex(s:&str)->Option<String>{
 if s.len()%2!=0||s.len()>32768{return None}
 let nib=|x:u8|->Option<u8>{match x{b'0'..=b'9'=>Some(x-b'0'),b'a'..=b'f'=>Some(x-b'a'+10),_=>None}};
 let mut b=Vec::with_capacity(s.len()/2);for pair in s.as_bytes().chunks_exact(2){b.push(nib(pair[0])?*16+nib(pair[1])?)}String::from_utf8(b).ok()
}
fn main(){let hexmode=std::env::args().nth(1).as_deref()==Some("--hex-v1");
 for line in io::stdin().lock().lines(){let result=match line{Ok(l)=>match l.split_once('\t'){Some((t,s)) if !s.contains('\t')=>if hexmode{match(hex(t),hex(s)){(Some(a),Some(b))=>extract(&a,&b),_=>"HOLD".into()}}else{extract(t,s)},_=>"HOLD".into()},Err(_)=>"HOLD".into()};println!("{}",result);}}
