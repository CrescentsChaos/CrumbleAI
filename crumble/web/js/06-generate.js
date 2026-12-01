/* ---------- generation: the whole reply is made first, then typed out ---------- */
const apiChar=(c=cur)=>{const{avatar,...x}=c;return x};
/* out-of-character messages are left out unless asked for: the characters, the memory and the summaries only know the story */
const apiHist=(a,withOoc=false)=>a.filter(m=>m.content&&m.content.trim()&&(withOoc||!m.ooc)).map(m=>({role:m.role,content:m.content,ts:m.ts,react:m.react,name:m.name,cid:m.cid,ooc:m.ooc,vis:m.vis,pl:m.pl,dyn:m.dyn}));
/* ---------- live reply: the text appears while the model is still writing it ---------- */
const liveFix=t=>{ // close a dangling *action*, "quote" or (aside) so the preview does not flip style when the closing mark arrives
 if(((t.replace(/\*\*/g,'').match(/\*/g)||[]).length)%2)t+='*';
 if(((t.match(/"/g)||[]).length)%2)t+='"';
 const o=(t.match(/\(/g)||[]).length-(t.match(/\)/g)||[]).length;return o>0?t+')'.repeat(o):t};
function liveAdd(d){const L=live;if(!L||!U.stream)return;L.raw+=d;if(!L.raf)L.raf=requestAnimationFrame(liveTick)}
function liveSet(t){const L=live;if(!L||!U.stream)return;L.raw=t;if(L.shown>t.length)L.shown=t.length;if(!L.raf)L.raf=requestAnimationFrame(liveTick)}   // the server sends the whole preview (already cleaned and length-capped), so what you watch is what stays
function liveStop(){if(live){cancelAnimationFrame(live.raf)}const t=live;live=null;return t}
function liveTick(){const L=live;if(!L)return;L.raf=0;
 const te=L.raw.lastIndexOf('</think>'),floor=te>=0?te+8:(L.raw.includes('<think>')?L.raw.length:0);   // thinking text is never shown: skip over it at once
 if(L.shown<floor)L.shown=floor;
 const back=L.raw.length-L.shown;if(back>0)L.shown+=Math.max(1,Math.min(back,Math.ceil(back*.2)));   // catch up smoothly: no jumps when several tokens arrive together
 livePaint();if(L.raw.length>L.shown)L.raf=requestAnimationFrame(liveTick)}
function livePaint(){const L=live;if(!L||!chat)return;const body=split(liveFix(L.raw.slice(0,L.shown))).body;if(!body)return;
 const mode=chat.cfg.mode,parts=mode=='text'&&!L.ooc?body.split(/\n+/).filter(Boolean):[body],sp=L.sp;
 let e=$('#pend');if(!e){showPending('');e=$('#pend')}
 if(!L.on){L.on=true;e.className='m assistant'+(L.ooc?' ooc':'');e.innerHTML=avatar(sp)+`<div class=bub><div class=nm>${esc(sp?.name||'Character')}</div><div id=lv></div></div>`}
 $('#lv').innerHTML=parts.map((p,k)=>{const h=fmt(p,mode!='text'),end=k==parts.length-1;return h?`<div class="tx${end?' live':''}">${h}${end?'<span class=caret></span>':''}</div>`:''}).join('');autoscroll()}
/* mood, memory and summary run after the reply, once you have been quiet for a moment, so they never hold up your next message */
const trackQ=new Map();let trackT=0;
let trackN=0;
function trackSoon(i){const m=hist[i];if(U.trackEvery>1&&hist.length>6&&(++trackN%U.trackEvery)){maybeSummarize();return}   // Settings: mood and memory are updated every 2nd reply (every one with trackEvery:1); the model reads the last 6 messages, so nothing is lost
 trackQ.set(G?m?.cid||'_':'_',i);clearTimeout(trackT);trackT=setTimeout(runTrack,1200)}
async function runTrack(){if(ctl||rounding||typingNow||($('#inp')&&$('#inp').value.trim())){trackT=setTimeout(runTrack,700);return}
 const jobs=[...trackQ.values()];trackQ.clear();for(const i of jobs){if(ctl||rounding){trackQ.set('_'+i,i);continue}await trackState(i)}if(trackQ.size)trackT=setTimeout(runTrack,900)}
async function gen(kind='reply',spk,cue,vis){
 if(!cur?.id||!chat||ctl)return null;skipTyping();
 const ooc=kind=='ooc',swp=kind=='swipe'||kind=='continue',li=swp?icLast():hist.length-1,last=hist[li];if(swp&&!last)return null;
 if(!vis&&swp&&!G&&last?.vis){const vc=placeChar(last.cid);if(vc)vis={char:vc,why:'chime',pl:last.pl}}   // a swipe or continue on a visitor's line stays theirs
 const sp=ooc?OOCSP:vis?vis.char:G?memberById(spk||last?.cid):cur;if(!sp)return null;
  if(!ooc&&U.rp!='off'&&isDead(sp.id))return 'pass';   // the dead do not speak
 const all=kind=='swipe'?hist.slice(0,li):hist,ic=all.filter(m=>!m.ooc),base=ooc?all:ic,lastU=[...ic].reverse().find(m=>m.role=='user'),started=Date.now(),
  lastO=ooc?[...hist].reverse().find(m=>m.role=='user'&&m.ooc):null;
 pendWho=ooc?OOCSP:(G||vis)?sp:null;ctl=new AbortController();busy(true);phase('reading…');live={raw:'',shown:0,on:false,raf:0,sp:pendWho||cur,ooc};
 const rt=setTimeout(()=>{if(pendLabel=='reading…')phase('typing…')},Math.min(350,200+(lastU?lastU.content.split(' ').length*10:0)));
 const a=ic.at(-1)?.ts,b=ic.at(-2)?.ts;
 const gap=ooc||!U.timeaware?0:kind=='nudge'||kind=='continue'?(Date.now()-(a||Date.now()))/1000:(a&&b?(a-b)/1000:0);
 const s=chat.state,ms=ooc?{summary:s.summary}:vis?{summary:s.summary,chron:s.chron,chron_in:s.chron_in,keep:s.keep}:G?{...mst(sp.id),summary:s.summary,chron:s.chron,chron_in:s.chron_in,keep:s.keep,log:undefined}:{...s,log:undefined},
  body={user:uname(),persona:U.persona,history:apiHist(base,ooc),turn:all.length,chat_id:chat.id,reason:kind=='nudge'&&cue&&cue.reason?cue.reason:undefined,kind:kind=='swipe'?'reply':kind,
  from:ooc?0:U.track&&s.summary?Math.max(0,Math.min(all.slice(0,s.sumUpto).filter(m=>!m.ooc).length,ic.length-2)):0,state:U.track?ms:{},scene:chat.cfg.scene,
  clock:U.timeaware?clock():'',story_start:chat.cfg.start||'',gap_s:gap,rp:{on:U.rp!='off',state:chat.rp||{},fx:lastU?.fx||'',cfg:rpCfg(),uskills:U.uskills||'',ugear:U.ugear||''},
  place:placeSpec(),doing:doingMap(),present:sceneOn()?presentIds():undefined,params:{...P,quick:U.quick,ground:U.ground!==false,fast:U.fast!==false,stream:!!U.stream,think:U.think,actions:U.actions,mode:chat.cfg.mode,length:chat.cfg.length,realism:U.realism,natural:U.natural,pers:persCfg(),mem:memCfg(),story:storyCfg(),dyn:dynCfg(),past:U.past!==false&&!chat.cfg.fresh}};
 body.ooc=ooc?{kind:lastO?.ooc||'discuss',notes:oocActive(all,'reply').filter(n=>n.oid!=lastO?.oid)}:{notes:oocActive(all,kind)};
 if(kind=='swipe'&&last)body.avoid=(last.sw?last.sw.map(x=>x.content):[last.content]).filter(Boolean);
 if(G){body.group=G.id;body.speaker=sp.id;body.cue=cue||{};body.circle=circ();body.affs=affMap();body.rom=romMap()}else if(vis){body.char=apiChar(sp);body.visit={main:cur.id,why:vis.why}}else body.char=apiChar();
 let res=null,err='';
 try{const r=await fetch('/api/chat',{method:'POST',signal:ctl.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(r.status==401){location.reload();return null}
  const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
  for(;;){const{done,value}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
   while((i=buf.indexOf('\n\n'))>=0){const l=buf.slice(0,i);buf=buf.slice(i+2);if(!l.startsWith('data: ')||l.slice(6)=='[DONE]')continue;
    const j=JSON.parse(l.slice(6));if(j.q!=null)phase('typing…');else if(j.t!=null)liveSet(j.t);else if(j.d!=null)liveAdd(j.d);else if(j.rs){if(live){cancelAnimationFrame(live.raf);Object.assign(live,{raw:'',shown:0,on:false,raf:0});if(j.rs>1)phase('refining…')}}else if(j.p)phase(j.p=='think'?'thinking…':'typing…');else if(j.done)res=j.done;else if(j.err)err=j.err}}
 }catch(e){err=e.name=='AbortError'?'aborted':(e.message||'Connection lost')}
 clearTimeout(rt);const ab=ctl.signal.aborted,L=liveStop();ctl=null;hidePending();pendWho=null;if(!rounding)busy(false);setStatus('online');
 if(ab){   // Stop keeps whatever was already written, like a person who trails off
  const part=L?split(liveFix(L.raw.slice(0,L.shown))).body.replace(/[*"(]\s*$/,'').trim():'';
  if(part.length>12&&!ooc&&(kind=='reply'||kind=='nudge')){hist.push({role:'assistant',content:part,ts:Date.now(),seen:started,...((G||vis)?{cid:sp.id,name:sp.name}:{}),...(vis?{vis:1,pl:vis.pl}:{})});saveChat()}
  draw();return null}
 if(res&&res.pass)return 'pass';
 if(!res||!res.text){draw();errBox(err||'The model returned nothing.',G&&!ooc?'round':kind);return null}
 let idx;const v={content:res.text,think:res.think,ts:Date.now(),stat:{tok:res.tok,ms:res.ms},pers:res.pers,wild:(!ooc&&res.world&&res.world.wild)||undefined,recalled:[...(res.recalled||[]),...(res.chron_used||[])],dyn:res.dyn||undefined};
 if(ooc){hist.push({role:'assistant',content:res.text,think:res.think,ts:Date.now(),stat:v.stat,ooc:lastO?.ooc||'discuss'});idx=hist.length-1}
 else if(kind=='swipe'){restore(last);if(!last.sw)last.sw=[{content:last.content,think:last.think,ts:last.ts,stat:last.stat,thought:last.thought,pers:last.pers}];
  last.sw.push(v);last.si=last.sw.length-1;Object.assign(last,v,{thought:'',react:''});idx=li}
 else if(kind=='continue'){last.content=last.content.trimEnd()+(chat.cfg.mode=='text'?'\n':'\n\n')+res.text;if(last.sw)last.sw[last.si].content=last.content;idx=li}
 else{hist.push({role:'assistant',...v,seen:started,nudge:kind=='nudge'?1:undefined,...((G||vis)?{cid:sp.id,name:sp.name}:{}),...(G&&cue&&cue.to?{to:cue.to}:{}),...(G&&cue&&CWHY[cue.why]?{why:cue.why}:{}),...(vis?{vis:1,pl:vis.pl}:{})});idx=hist.length-1}
 $('#ctxm').textContent=(res.cut?'Reply hit the length cap and was trimmed to a full sentence. Use Continue for more. · ':'')+`prompt ${res.ctx_used.toLocaleString()} / ${res.ctx.toLocaleString()} tokens`+(res.recalled?.length?` · recalled ${res.recalled.length} ${res.recalled.length==1?'memory':'memories'}`:'')+(res.squeeze?` · compacted (details kept)`:'')+(res.dropped?` · ${res.dropped} oldest messages left out of the window (their details are kept)`:'');
  if(res.chron_add?.length&&!ooc){const cs=chat.state;cs.chron_in=[...(cs.chron_in||[]),...res.chron_add].slice(-80)}
  if(res.mem&&!ooc&&U.mem){if(G&&sp&&sp.id!='__narrator__'&&!vis)mst(sp.id).mem=res.mem;else if(!G&&!vis)chat.state.mem=res.mem}   // the server read the chat and kept the memory: adopt its copy
 if(res.world&&!ooc&&!vis&&res.world.on!==false){W.info=res.world;worldHead()}
 saveChat();draw();beep();lastAct=Date.now();
 if(U.tts&&!ooc)speak(hist[idx].content);
 if(!U.stream)await typeMsg(idx);lastAct=Date.now();
 if(!ooc&&!vis){observeFx(hist[idx].content,hist[idx]);trackSoon(idx);if(G&&sp.id!='__narrator__'&&kind!='continue'){const pv=hist[idx-1];circleSeen(hist[idx],sp.id,hist[idx].content,pv?(pv.role=='user'?'user':pv.cid):null)}}return true}
async function post(t,forced,nofx){const m={role:'user',content:t,ts:Date.now()};hist.push(m);autoRuns=0;if(G)circleUser(m,t);beep(520,.05);nudges=0;lastAct=Date.now();draw();feelPeek(t);worldRefresh();
 if(U.rp!='off'&&!nofx){await resolveFx(m,forced);draw();if(!m.card&&!m.fx)observeFx(m.content,m)}
 saveChat();if(doingNow())doingLater=true;else await doingEnsure();if(!G&&U.rp!='off'&&isDead(cur.id)){bodyToast('☠',cur.name+' is dead','They cannot answer. Only a resurrection can change that.');return}
 if(G)await round();else if(await gen('reply')===true){await placeVisit(t);placeSuggest(t)}
 if(doingLater){doingLater=false;doingEnsure({quiet:1})}}   // an out-of-date answer is used for this reply and refreshed afterwards, while you read
async function send(){let t=$('#inp').value.trim();if(!t||ctl||rounding||!cur?.id||!chat)return;skipTyping();window.speechSynthesis?.cancel();
 $('#inp').value='';$('#inp').style.height='';hideMnu();
 const o=oocRoute(t);   // out of character? (OOC button, ((text)), //text, ooc: text, /ooc /correct /setting /direct) or back in with /ic
 if(o){if('mode' in o)return oocSet(o.mode,o.kind);if('ooc' in o)return postOoc(o.ooc,o.kind);t=o.ic}
 if(t[0]=='/'&&placesSlash(t))return;
 if(t[0]=='/'){const r=slash(t);if(r)return post(r.text,r.forced,r.nofx)}
 const f=armed;armed=null;armUI();return post(t,f)}

/* ---------- inner state + long-term memory (runs after the reply, never delays it) ---------- */
async function trackState(i){
 if(!U.track||!S.loaded||!chat)return;const ch=chat,m=hist[i];if(!m||m.vis)return;
 const sp=G?memberById(m.cid):cur;if(!sp||sp.id=='__narrator__')return;if(U.rp!='off'&&isDead(sp.id))return;
 const stt=G?mst(sp.id):ch.state,{log,mem:memPrev,...rest}=stt,snap=JSON.stringify(rest);
 try{const r=await api('/api/track','POST',{char:apiChar(sp),user:uname(),persona:U.persona,history:apiHist(hist.slice(Math.max(0,i-5),i+1)),state:G?{...stt,chron:ch.state.chron,chron_in:ch.state.chron_in}:stt,group:G?G.id:undefined,chat_id:chat.id,pers:persCfg(),mem:memCfg(),turn:i+1,used:m.recalled||[]});
  if(r.err||!r.state||chat!==ch||hist[i]!==m)return;
  if(U.mem)m.mundo={add:r.mem_added||[],scene:memPrev?.scene||'',recent:memPrev?.recent||[]};
  m.snap=snap;if(G)m.snapc=sp.id;m.thought=r.thought||'';hist.forEach((x,k)=>{if(k<i-6){delete x.snap;delete x.snapc}});
  if(G){const{chron,...rs}=r.state;ch.state.members[sp.id]={...stt,...rs};if(chron)ch.state.chron=chron}else ch.state={...ch.state,...r.state};delete ch.state.chron_in;bondAfterTrack(m,G?sp.id:cur.id,r);
  head();redrawMsg(i);saveChat();if(!$('#mem').hidden)renderMem();maybeSummarize()}catch(e){}}
const SUM_EVERY=14,SUM_KEEP=4;   // auto-summarize every 14 new messages; the newest 4 stay word-for-word in the prompt
let sumBusy=false;
async function maybeSummarize(force){
 if((!force&&!U.track)||!S.loaded||!chat||sumBusy)return;const ch=chat,s=ch.state,upto=force?hist.length:hist.length-SUM_KEEP;
 const press=hist.slice(s.sumUpto,upto).reduce((a,x)=>a+(x.content||'').length,0)/3.4>1500;   // a long stretch of text is folded in sooner: the prompt stays well under the context limit
  if((!force&&upto-s.sumUpto<(press?4:SUM_EVERY))||upto<=s.sumUpto)return;
 sumBusy=true;try{
 const r=await api('/api/summarize','POST',{char:apiChar(),user:uname(),persona:U.persona,group:G?G.id:undefined,place:placeSpecAt(upto),history:apiHist(hist.slice(s.sumUpto,upto)),summary:s.summary,turn0:s.sumUpto,keep:s.keep,aff:G?undefined:s.affection});
 if(r.summary&&chat===ch){s.summary=r.summary;s.sumUpto=upto;if(r.keep)s.keep=r.keep;if(r.chron_add?.length)s.chron_in=[...(s.chron_in||[]),...r.chron_add].slice(-120);saveChat();if(!$('#mem').hidden)renderMem()}return r}finally{sumBusy=false}}
