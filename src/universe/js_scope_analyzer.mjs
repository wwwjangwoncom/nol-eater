/**
 * Real JavaScript Lexer + Recursive-Descent AST Parser + Lexical Scope Analyzer
 * - Zero regex-based identifier/scope hacks!
 * - Properly handles:
 *   * `var` & `function` hoisting to enclosing function/program scope
 *   * `let` / `const` / `class` / `catch` block scoping
 *   * Function parameters (defaults, rest `...args`, object/array destructuring)
 *   * Named function expressions, arrow functions (`x => ...`, `(a, b) => ...`)
 *   * Property names (`obj.prop`, `{ prop: val }`) vs computed properties (`obj[prop]`, `{ [prop]: val }`) vs shorthand (`{ prop }`)
 *   * Labeled statements (`outer: while (...) { break outer; }`)
 *   * RegExp literals vs division `/`, template literals with `${expr}`
 * - Any identifier not bound in lexical scope and not in `allowedGlobals` is reported as undefined (`freeIdentifiers`).
 */

const KEYWORDS=new Set([
 'break','case','catch','class','const','continue','debugger','default','delete','do',
 'else','export','extends','false','finally','for','function','if','import','in',
 'instanceof','let','new','null','return','super','switch','this','throw','true',
 'try','typeof','var','void','while','with','yield','await','static','async'
])

const REGEX_PREV_KW=new Set([
 'return','case','throw','in','instanceof','typeof','void','delete','new','else','do','yield','await','of'
])

function isIdStart(ch){
 const c=ch.charCodeAt(0)
 return (c>=65&&c<=90)||(c>=97&&c<=122)||c===95||c===36||c>=128
}
function isIdPart(ch){
 const c=ch.charCodeAt(0)
 return isIdStart(ch)||(c>=48&&c<=57)
}
function isDigit(ch){const c=ch.charCodeAt(0);return c>=48&&c<=57}
function isHexDigit(ch){const c=ch.charCodeAt(0);return (c>=48&&c<=57)||(c>=65&&c<=70)||(c>=97&&c<=102)}
function isSpace(ch){return ch===' '||ch==='\t'||ch==='\r'||ch==='\n'||ch==='\f'||ch==='\v'||ch==='\uFEFF'}

const MULTI_PUNCS=[
 '>>>=','===','!==','>>>','<<=','>>=','**=','&&=','||=','??=','...',
 '=>','?.','??','&&','||','++','--','<=','>=','==','!=','+=','-=','*=','/=','%=','&=','|=','^=','<<','>>','**'
]

export function tokenizeJS(src){
 const tokens=[]
 const len=src.length
 let i=0,line=1,col=1
 const tplBraceStack=[] // tracks open `{` depth inside `${...}` template expressions

 const canStartRegex=()=>{
  if(!tokens.length)return true
  const prev=tokens[tokens.length-1]
  if(prev.type==='kw')return REGEX_PREV_KW.has(prev.val)
  if(prev.type==='id'||prev.type==='num'||prev.type==='str'||prev.type==='regex')return false
  if(prev.type==='punc'){
   if(prev.val===')'||prev.val===']'||prev.val==='++'||prev.val==='--'||prev.val==='}')return false
   return true
  }
  return true
 }

 const readTemplateChunk=()=>{
  // Reads template characters until `` ` `` or `${`
  let s=''
  while(i<len){
   const ch=src[i]
   if(ch==='\\'){
    s+=ch;i++;col++
    if(i<len){if(src[i]==='\n'){line++;col=1}else col++;s+=src[i];i++}
    continue
   }
   if(ch==='`'){i++;col++;tokens.push({type:'str',val:s,line,col});return false}
   if(ch==='$'&&src[i+1]==='{'){
    i+=2;col+=2
    tokens.push({type:'str',val:s,line,col})
    tokens.push({type:'punc',val:'+',line,col})
    tokens.push({type:'punc',val:'(',line,col})
    tplBraceStack.push(0)
    return true
   }
   if(ch==='\n'){line++;col=1}else col++
   s+=ch;i++
  }
  throw SyntaxError(`Unterminated template literal at line ${line}`)
 }

 while(i<len){
  const ch=src[i]
  if(isSpace(ch)){
   if(ch==='\n'){line++;col=1}else col++
   i++;continue
  }
  // Line comment
  if(ch==='/'&&src[i+1]==='/'){
   i+=2;col+=2
   while(i<len&&src[i]!=='\n'){i++;col++}
   continue
  }
  // Block comment
  if(ch==='/'&&src[i+1]==='*'){
   i+=2;col+=2
   let closed=false
   while(i<len){
    if(src[i]==='*'&&src[i+1]==='/'){i+=2;col+=2;closed=true;break}
    if(src[i]==='\n'){line++;col=1}else col++
    i++
   }
   if(!closed)throw SyntaxError(`Unterminated block comment at line ${line}`)
   continue
  }
  const startLine=line,startCol=col
  // String literal
  if(ch==='"'||ch==="'"){
   const q=ch;i++;col++
   let val=''
   let closed=false
   while(i<len){
    const c=src[i]
    if(c==='\\'){
     i++;col++
     if(i<len){if(src[i]==='\n'){line++;col=1}else col++;val+=src[i];i++}
     continue
    }
    if(c===q){i++;col++;closed=true;break}
    if(c==='\n')throw SyntaxError(`Unterminated string at line ${startLine}`)
    val+=c;i++;col++
   }
   if(!closed)throw SyntaxError(`Unterminated string at line ${startLine}`)
   tokens.push({type:'str',val,line:startLine,col:startCol})
   continue
  }
  // Template literal
  if(ch==='`'){
   i++;col++
   readTemplateChunk()
   continue
  }
  // Closing brace of `${...}` inside template literal
  if(ch==='}'&&tplBraceStack.length>0&&tplBraceStack[tplBraceStack.length-1]===0){
   tplBraceStack.pop()
   i++;col++
   tokens.push({type:'punc',val:')',line:startLine,col:startCol})
   tokens.push({type:'punc',val:'+',line:startLine,col:startCol})
   readTemplateChunk()
   continue
  }
  // RegExp literal vs division
  if(ch==='/'&&canStartRegex()){
   i++;col++
   let inClass=false,closed=false,pat=''
   while(i<len){
    const c=src[i]
    if(c==='\\'){
     pat+=c;i++;col++
     if(i<len){pat+=src[i];i++;col++}
     continue
    }
    if(c==='['){inClass=true;pat+=c;i++;col++;continue}
    if(c===']'){inClass=false;pat+=c;i++;col++;continue}
    if(c==='/'&&!inClass){i++;col++;closed=true;break}
    if(c==='\n')throw SyntaxError(`Unterminated regex at line ${startLine}`)
    pat+=c;i++;col++
   }
   if(!closed)throw SyntaxError(`Unterminated regex at line ${startLine}`)
   let flags=''
   while(i<len&&isIdPart(src[i])){flags+=src[i];i++;col++}
   tokens.push({type:'regex',val:`/${pat}/${flags}`,line:startLine,col:startCol})
   continue
  }
  // Number literal
  if(isDigit(ch)||(ch==='.'&&i+1<len&&isDigit(src[i+1]))){
   let num=''
   if(ch==='0'&&(src[i+1]==='x'||src[i+1]==='X')){
    num+=src[i]+src[i+1];i+=2;col+=2
    while(i<len&&(isHexDigit(src[i])||src[i]==='_')){num+=src[i];i++;col++}
   }else if(ch==='0'&&(src[i+1]==='b'||src[i+1]==='B'||src[i+1]==='o'||src[i+1]==='O')){
    num+=src[i]+src[i+1];i+=2;col+=2
    while(i<len&&(isDigit(src[i])||src[i]==='_')){num+=src[i];i++;col++}
   }else{
    while(i<len&&(isDigit(src[i])||src[i]==='_')){num+=src[i];i++;col++}
    if(i<len&&src[i]==='.'){
     num+='.';i++;col++
     while(i<len&&(isDigit(src[i])||src[i]==='_')){num+=src[i];i++;col++}
    }
    if(i<len&&(src[i]==='e'||src[i]==='E')){
     num+=src[i];i++;col++
     if(i<len&&(src[i]==='+'||src[i]==='-')){num+=src[i];i++;col++}
     while(i<len&&(isDigit(src[i])||src[i]==='_')){num+=src[i];i++;col++}
    }
   }
   if(i<len&&src[i]==='n'){num+='n';i++;col++}
   tokens.push({type:'num',val:num,line:startLine,col:startCol})
   continue
  }
  // Identifier or keyword
  if(isIdStart(ch)){
   let id=''
   while(i<len&&isIdPart(src[i])){id+=src[i];i++;col++}
   tokens.push({type:KEYWORDS.has(id)?'kw':'id',val:id,line:startLine,col:startCol})
   continue
  }
  // Track nested `{}` inside template expressions
  if(ch==='{'&&tplBraceStack.length>0)tplBraceStack[tplBraceStack.length-1]++
  else if(ch==='}'&&tplBraceStack.length>0)tplBraceStack[tplBraceStack.length-1]--

  // Multi-character punctuators
  let matched=null
  for(const p of MULTI_PUNCS){
   if(src.startsWith(p,i)){matched=p;break}
  }
  if(matched){
   tokens.push({type:'punc',val:matched,line:startLine,col:startCol})
   i+=matched.length;col+=matched.length
   continue
  }
  // Single-character punctuator
  tokens.push({type:'punc',val:ch,line:startLine,col:startCol})
  i++;col++
 }
 tokens.push({type:'eof',val:'',line,col})
 return tokens
}

export const DEFAULT_ALLOWED_SANDBOX_GLOBALS=new Set([
 'Math','Number','String','Array','Object','JSON','Boolean','RegExp',
 'isNaN','isFinite','parseInt','parseFloat','Error','TypeError','RangeError',
 'undefined','NaN','Infinity','arguments'
])

/**
 * Full recursive-descent JS parser + lexical scope analyzer.
 * Returns:
 *   { ok, parseError, declaredTopLevel: [...], freeIdentifiers: [...], allReferences: [...] }
 */
export function analyzeJsScope(code,allowedGlobals=DEFAULT_ALLOWED_SANDBOX_GLOBALS){
 let tokens
 try{
  tokens=tokenizeJS(String(code||''))
 }catch(e){
  return {ok:false,parseError:`Lexer error: ${e.message}`,declaredTopLevel:[],freeIdentifiers:[],allReferences:[]}
 }

 let pos=0
 const peek=(off=0)=>tokens[Math.min(pos+off,tokens.length-1)]
 const next=()=>tokens[pos++]
 const isPunc=(v,off=0)=>{const t=peek(off);return t.type==='punc'&&t.val===v}
 const isKw=(v,off=0)=>{const t=peek(off);return t.type==='kw'&&t.val===v}
 const matchPunc=v=>{if(isPunc(v)){pos++;return true}return false}
 const matchKw=v=>{if(isKw(v)){pos++;return true}return false}
 const expectPunc=v=>{if(!matchPunc(v))throw SyntaxError(`Expected '${v}' at line ${peek().line}, got '${peek().val}'`)}
 const isNameTok=(t)=>t.type==='id'||t.type==='kw'

 const rootScope={kind:'program',parent:null,decls:new Set()}
 let curScope=rootScope
 const refs=[] // { name, scope, line }

 const pushScope=(kind)=>{
  const s={kind,parent:curScope,decls:new Set()}
  curScope=s
  return s
 }
 const popScope=()=>{curScope=curScope.parent}
 const nearestVarScope=()=>{
  let s=curScope
  while(s&&s.kind!=='function'&&s.kind!=='program')s=s.parent
  return s||rootScope
 }
 const declareVar=(name)=>{if(name)nearestVarScope().decls.add(name)}
 const declareLex=(name)=>{if(name)curScope.decls.add(name)}
 const recordRef=(name,line)=>{if(name)refs.push({name,scope:curScope,line})}

 function parseBindingPattern(kind){
  // kind: 'var' | 'lex'
  const bind=kind==='var'?declareVar:declareLex
  const t=peek()
  if(t.type==='id'||(t.type==='kw'&&(t.val==='async'||t.val==='await'||t.val==='yield'||t.val==='static'||t.val==='let'))){
   next();bind(t.val);return
  }
  if(matchPunc('{')){
   while(!isPunc('}')&&peek().type!=='eof'){
    if(matchPunc('...')){parseBindingPattern(kind);matchPunc(',');continue}
    const keyTok=next()
    if(keyTok.type==='punc'&&keyTok.val==='['){
     parseExpression()
     expectPunc(']')
     expectPunc(':')
     parseBindingPattern(kind)
    }else if(matchPunc(':')){
     parseBindingPattern(kind)
    }else{
     bind(keyTok.val)
    }
    if(matchPunc('='))parseAssignExpr()
    if(!matchPunc(','))break
   }
   expectPunc('}')
   return
  }
  if(matchPunc('[')){
   while(!isPunc(']')&&peek().type!=='eof'){
    if(matchPunc(','))continue
    if(matchPunc('...')){parseBindingPattern(kind);matchPunc(',');break}
    parseBindingPattern(kind)
    if(matchPunc('='))parseAssignExpr()
    if(!matchPunc(','))break
   }
   expectPunc(']')
   return
  }
  throw SyntaxError(`Invalid binding pattern '${t.val}' at line ${t.line}`)
 }

 function parseParamList(){
  expectPunc('(')
  while(!isPunc(')')&&peek().type!=='eof'){
   matchPunc('...')
   parseBindingPattern('lex')
   if(matchPunc('='))parseAssignExpr()
   if(!matchPunc(','))break
  }
  expectPunc(')')
 }

 function parseFunctionBody(isExpr,nameTok){
  pushScope('function')
  curScope.decls.add('arguments')
  if(isExpr&&nameTok)curScope.decls.add(nameTok.val)
  parseParamList()
  expectPunc('{')
  while(!isPunc('}')&&peek().type!=='eof')parseStatement()
  expectPunc('}')
  popScope()
 }

 function parseVarDeclList(kind,inFor=false){
  while(true){
   parseBindingPattern(kind)
   if(matchPunc('='))parseAssignExpr(inFor)
   if(!matchPunc(','))break
  }
 }

 function parseBlock(){
  expectPunc('{')
  pushScope('block')
  while(!isPunc('}')&&peek().type!=='eof')parseStatement()
  expectPunc('}')
  popScope()
 }

 function parseStatement(){
  const t=peek()
  if(t.type==='eof')return
  if(matchPunc(';'))return
  if(isPunc('{')){parseBlock();return}
  if(isKw('var')){next();parseVarDeclList('var');matchPunc(';');return}
  if(isKw('const')||(isKw('let')&&(peek(1).type==='id'||isPunc('{',1)||isPunc('[',1)))){
   next();parseVarDeclList('lex');matchPunc(';');return
  }
  if(isKw('async')&&isKw('function',1)){
   next()
   // fallthrough to function
  }
  if(isKw('function')){
   next()
   matchPunc('*')
   let nameTok=null
   if(peek().type==='id'){nameTok=next();declareVar(nameTok.val)}
   parseFunctionBody(false,nameTok)
   return
  }
  if(isKw('class')){
   next()
   if(peek().type==='id')declareLex(next().val)
   if(matchKw('extends'))parseLeftHandSide()
   parseClassBody()
   return
  }
  if(isKw('if')){
   next();expectPunc('(');parseExpression();expectPunc(')');parseStatement()
   if(matchKw('else'))parseStatement()
   return
  }
  if(isKw('while')){
   next();expectPunc('(');parseExpression();expectPunc(')');parseStatement()
   return
  }
  if(isKw('do')){
   next();parseStatement();expectKw('while');expectPunc('(');parseExpression();expectPunc(')');matchPunc(';')
   return
  }
  if(isKw('for')){
   next()
   matchKw('await')
   expectPunc('(')
   pushScope('block')
   if(!isPunc(';')){
    if(isKw('var')){
     next();parseVarDeclList('var',true)
    }else if(isKw('const')||isKw('let')){
     next();parseVarDeclList('lex',true)
    }else{
     parseExpression(true)
    }
   }
   if(matchKw('in')||(peek().type==='id'&&peek().val==='of'&&(next(),true))){
    parseExpression()
    expectPunc(')')
   }else{
    expectPunc(';')
    if(!isPunc(';'))parseExpression()
    expectPunc(';')
    if(!isPunc(')'))parseExpression()
    expectPunc(')')
   }
   parseStatement()
   popScope()
   return
  }
  if(isKw('switch')){
   next();expectPunc('(');parseExpression();expectPunc(')');expectPunc('{')
   pushScope('block')
   while(!isPunc('}')&&peek().type!=='eof'){
    if(matchKw('case')){parseExpression();expectPunc(':')}
    else if(matchKw('default')){expectPunc(':')}
    else parseStatement()
   }
   expectPunc('}')
   popScope()
   return
  }
  if(isKw('try')){
   next();parseBlock()
   if(matchKw('catch')){
    pushScope('block')
    if(matchPunc('(')){parseBindingPattern('lex');expectPunc(')')}
    expectPunc('{')
    while(!isPunc('}')&&peek().type!=='eof')parseStatement()
    expectPunc('}')
    popScope()
   }
   if(matchKw('finally'))parseBlock()
   return
  }
  if(isKw('return')||isKw('throw')){
   const kw=next()
   if(!isPunc(';')&&!isPunc('}')&&peek().type!=='eof'&&peek().line===kw.line){
    parseExpression()
   }
   matchPunc(';')
   return
  }
  if(isKw('break')||isKw('continue')){
   const kw=next()
   if(peek().type==='id'&&peek().line===kw.line)next() // label name is NOT a variable ref!
   matchPunc(';')
   return
  }
  if(isKw('debugger')){next();matchPunc(';');return}
  if(isKw('with')){next();expectPunc('(');parseExpression();expectPunc(')');parseStatement();return}
  // Labeled statement: `ident : stmt`
  if(t.type==='id'&&isPunc(':',1)){
   next();next() // skip label & ':'
   parseStatement()
   return
  }
  parseExpression()
  matchPunc(';')
 }

 function expectKw(v){if(!matchKw(v))throw SyntaxError(`Expected '${v}' at line ${peek().line}, got '${peek().val}'`)}

 function parseClassBody(){
  expectPunc('{')
  while(!isPunc('}')&&peek().type!=='eof'){
   if(matchPunc(';'))continue
   matchKw('static')
   if((peek().type==='id'&&(peek().val==='get'||peek().val==='set'))&&!isPunc('(',1))next()
   matchKw('async')
   matchPunc('*')
   if(matchPunc('[')){parseExpression();expectPunc(']')}
   else next() // method/field name
   if(isPunc('(')){parseFunctionBody(false,null)}
   else if(matchPunc('=')){parseAssignExpr();matchPunc(';')}
   else matchPunc(';')
  }
  expectPunc('}')
 }

 function parseExpression(inFor=false){
  parseAssignExpr(inFor)
  while(matchPunc(','))parseAssignExpr(inFor)
 }

 const ASSIGN_OPS=new Set(['=','+=','-=','*=','/=','%=','**=','<<=','>>=','>>>=','&=','|=','^=','&&=','||=','??='])

 // Lookahead to detect arrow function `(params) => ...`
 function tryParseArrowFunction(){
  const savedPos=pos
  const savedRefsLen=refs.length
  // Single identifier arrow: `x => ...`
  if(peek().type==='id'&&isPunc('=>',1)){
   const paramTok=next()
   next() // '=>'
   pushScope('function')
   curScope.decls.add(paramTok.val)
   if(isPunc('{')){
    expectPunc('{')
    while(!isPunc('}')&&peek().type!=='eof')parseStatement()
    expectPunc('}')
   }else{
    parseAssignExpr()
   }
   popScope()
   return true
  }
  // Parenthesized arrow: `(a, b = 1, ...c) => ...`
  if(isPunc('(')){
   // Scan matching `)` and check if immediately followed by `=>`
   let depth=0,idx=pos
   while(idx<tokens.length){
    const tk=tokens[idx]
    if(tk.type==='punc'&&tk.val==='(')depth++
    else if(tk.type==='punc'&&tk.val===')'){depth--;if(depth===0)break}
    idx++
   }
   if(idx+1<tokens.length&&tokens[idx+1].type==='punc'&&tokens[idx+1].val==='=>'){
    try{
     pushScope('function')
     parseParamList()
     expectPunc('=>')
     if(isPunc('{')){
      expectPunc('{')
      while(!isPunc('}')&&peek().type!=='eof')parseStatement()
      expectPunc('}')
     }else{
      parseAssignExpr()
     }
     popScope()
     return true
    }catch{
     curScope=curScope.parent||rootScope
     pos=savedPos
     refs.length=savedRefsLen
    }
   }
  }
  return false
 }

 function parseAssignExpr(inFor=false){
  if(isKw('async')&&(isPunc('(',1)||(peek(1).type==='id'&&isPunc('=>',2)))){
   const saved=pos;next()
   if(tryParseArrowFunction())return
   pos=saved
  }
  if(tryParseArrowFunction())return
  parseConditionalExpr(inFor)
  if(peek().type==='punc'&&ASSIGN_OPS.has(peek().val)){
   next()
   parseAssignExpr(inFor)
  }
 }

 function parseConditionalExpr(inFor=false){
  parseBinaryExpr(1,inFor)
  if(matchPunc('?')){
   parseAssignExpr(false)
   expectPunc(':')
   parseAssignExpr(inFor)
  }
 }

 const BIN_PREC={
  '??':1,'||':2,'&&':3,'|':4,'^':5,'&':6,
  '==':7,'!=':7,'===':7,'!==':7,
  '<':8,'<=':8,'>':8,'>=':8,'in':8,'instanceof':8,
  '<<':9,'>>':9,'>>>':9,
  '+':10,'-':10,
  '*':11,'/':11,'%':11,
  '**':12
 }

 function parseBinaryExpr(minPrec,inFor=false){
  parseUnaryExpr()
  while(true){
   const t=peek()
   let op=null
   if(t.type==='punc'&&BIN_PREC[t.val]!==undefined)op=t.val
   else if(t.type==='kw'&&(t.val==='instanceof'||(t.val==='in'&&!inFor)))op=t.val
   if(!op||BIN_PREC[op]<minPrec)break
   const prec=BIN_PREC[op]
   next()
   parseBinaryExpr(op==='**'?prec:prec+1,inFor)
  }
 }

 function parseUnaryExpr(){
  const t=peek()
  if((t.type==='kw'&&(t.val==='typeof'||t.val==='void'||t.val==='delete'||t.val==='await'))||
     (t.type==='punc'&&(t.val==='!'||t.val==='~'||t.val==='+'||t.val==='-'||t.val==='++'||t.val==='--'))){
   next()
   parseUnaryExpr()
   return
  }
  parseLeftHandSide()
  if(isPunc('++')||isPunc('--'))next()
 }

 function parseLeftHandSide(){
  if(matchKw('new')){
   if(matchPunc('.')){next();return} // new.target
   parseLeftHandSide()
   return
  }
  parsePrimaryExpr()
  while(true){
   if(matchPunc('.')){
    if(isNameTok(peek()))next() // property name is NOT a variable ref!
   }else if(matchPunc('?.')){
    if(matchPunc('[')){parseExpression();expectPunc(']')}
    else if(matchPunc('(')){parseArgList()}
    else if(isNameTok(peek()))next()
   }else if(matchPunc('[')){
    parseExpression();expectPunc(']')
   }else if(matchPunc('(')){
    parseArgList()
   }else break
  }
 }

 function parseArgList(){
  while(!isPunc(')')&&peek().type!=='eof'){
   matchPunc('...')
   parseAssignExpr()
   if(!matchPunc(','))break
  }
  expectPunc(')')
 }

 function parsePrimaryExpr(){
  const t=peek()
  if(t.type==='num'||t.type==='str'||t.type==='regex'){next();return}
  if(t.type==='kw'&&(t.val==='true'||t.val==='false'||t.val==='null'||t.val==='this'||t.val==='super')){next();return}
  if(isKw('async')&&isKw('function',1)){next()}
  if(isKw('function')){
   next()
   matchPunc('*')
   let nameTok=null
   if(peek().type==='id')nameTok=next()
   parseFunctionBody(true,nameTok)
   return
  }
  if(isKw('class')){
   next()
   pushScope('block')
   if(peek().type==='id')declareLex(next().val)
   if(matchKw('extends'))parseLeftHandSide()
   parseClassBody()
   popScope()
   return
  }
  if(matchPunc('(')){
   parseExpression()
   expectPunc(')')
   return
  }
  if(matchPunc('[')){
   while(!isPunc(']')&&peek().type!=='eof'){
    if(matchPunc(','))continue
    matchPunc('...')
    parseAssignExpr()
    if(!matchPunc(','))break
   }
   expectPunc(']')
   return
  }
  if(matchPunc('{')){
   while(!isPunc('}')&&peek().type!=='eof'){
    if(matchPunc('...')){parseAssignExpr();if(!matchPunc(','))break;continue}
    // Method / getter / setter / property
    if(isKw('async')&&!isPunc(':',1)&&!isPunc(',',1)&&!isPunc('}',1))next()
    matchPunc('*')
    if(peek().type==='id'&&(peek().val==='get'||peek().val==='set')&&!isPunc(':',1)&&!isPunc('(',1)&&!isPunc(',',1)&&!isPunc('}',1)){
     next()
    }
    if(matchPunc('[')){
     parseAssignExpr();expectPunc(']')
     if(matchPunc(':'))parseAssignExpr()
     else if(isPunc('('))parseFunctionBody(false,null)
    }else{
     const keyTok=next()
     if(matchPunc(':')){
      parseAssignExpr()
     }else if(isPunc('(')){
      parseFunctionBody(false,null)
     }else{
      // Shorthand property `{ x }` or `{ x = 1 }` -> `x` IS a variable reference!
      if(keyTok.type==='id')recordRef(keyTok.val,keyTok.line)
      if(matchPunc('='))parseAssignExpr()
     }
    }
    if(!matchPunc(','))break
   }
   expectPunc('}')
   return
  }
  if(t.type==='id'||(t.type==='kw'&&(t.val==='async'||t.val==='let'||t.val==='static'||t.val==='yield'||t.val==='await'))){
   next()
   recordRef(t.val,t.line)
   return
  }
  throw SyntaxError(`Unexpected token '${t.val}' (${t.type}) at line ${t.line}:${t.col}`)
 }

 try{
  while(peek().type!=='eof')parseStatement()
 }catch(e){
  return {ok:false,parseError:e.message,declaredTopLevel:[...rootScope.decls],freeIdentifiers:[],allReferences:[]}
 }

 // Resolve every identifier reference up the lexical scope chain
 const freeSet=new Set()
 const allRefNames=new Set()
 for(const r of refs){
  allRefNames.add(r.name)
  let s=r.scope,found=false
  while(s){
   if(s.decls.has(r.name)){found=true;break}
   s=s.parent
  }
  if(!found&&!allowedGlobals.has(r.name))freeSet.add(r.name)
 }

 return {
  ok:true,
  parseError:null,
  declaredTopLevel:[...rootScope.decls],
  freeIdentifiers:[...freeSet].sort(),
  allReferences:[...allRefNames].sort()
 }
}

/**
 * Convenience wrapper for foreign_js_sandbox.mjs:
 * Returns { ok, parseError, undefinedIdentifiers }
 */
export function findUndefinedIdentifiers(code,allowedGlobals=DEFAULT_ALLOWED_SANDBOX_GLOBALS){
 const res=analyzeJsScope(code,allowedGlobals)
 return {
  ok:res.ok&&res.freeIdentifiers.length===0,
  parseError:res.parseError,
  undefinedIdentifiers:res.freeIdentifiers
 }
}
