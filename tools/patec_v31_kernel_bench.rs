//! Direct native kernel timing, excluding framing, process start and output IO.
#[path="patec_v3_native.rs"] mod native;
use std::io::{self,BufRead,Write};
use std::time::Instant;
fn hex(s:&str)->Option<Vec<u8>>{if s.len()%2!=0||s.len()>32768{return None}let nib=|x:u8|->Option<u8>{match x{b'0'..=b'9'=>Some(x-b'0'),b'a'..=b'f'=>Some(x-b'a'+10),_=>None}};let mut v=Vec::with_capacity(s.len()/2);for p in s.as_bytes().chunks_exact(2){v.push(nib(p[0])?*16+nib(p[1])?)}Some(v)}
fn main(){let mut rows=Vec::new();for line in io::stdin().lock().lines(){let l=line.expect("valid framed row");let(t,s)=l.split_once('\t').expect("frame");rows.push((hex(t).expect("task"),hex(s).expect("text")));}let mut out=[0u8;64];let mut receipts=Vec::with_capacity(rows.len());for(t,s) in rows{let start=Instant::now();let n=unsafe{native::patec_extract(t.as_ptr(),t.len(),s.as_ptr(),s.len(),out.as_mut_ptr(),out.len())};let dt=start.elapsed().as_nanos();assert!(n>0&&n<=out.len());receipts.push((dt,out[..n].to_vec()));}let mut w=io::BufWriter::new(io::stdout().lock());for(ns,label) in receipts{writeln!(w,"{}\t{}",ns,std::str::from_utf8(&label).unwrap()).unwrap();}}

