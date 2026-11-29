/* Trening, Otvaranja, Navike, brojač !! i „Pitaj trenera“.
   Učitava se pre glavne skripte u viewer.html i koristi njene globalne: S, $, api, esc, ico, renderAll... */
const START_FEN='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const X={
  t:{train:null,ans:null,extra:false,note:null,   // trening
     ops:null,op:null,view:null,level:'easy',     // otvaranja
     hab:null,                                    // navike
     brl:null,brlOpen:false,                      // brojač
     chat:{},draft:'',asking:false,               // pitaj trenera
     loading:false,err:null},
  MODES:{train:'#trening',open:'#otvaranja',hab:'#navike'},
  active(){return S.mode==='train'||S.mode==='open'||S.mode==='hab'},
  free(fen,flip,extra){S.flip=!!flip;S.free=Object.assign({fen,arrows:[],last:null,mark:null},extra||{});S.sel=null;S.tryRes=null},
  leave(quiet){if(!X.active())return;S.mode='normal';S.free=null;S.sel=null;S.tryRes=null;
    if(S.cur)S.flip=S.cur.color==='black';history.replaceState(null,'',location.pathname);if(!quiet)renderAll()},
  async go(mode){
    if(S.mode===mode){X.leave();return}
    S.mode=mode;resetView();X.t.err=null;X.free(START_FEN,false);history.replaceState(null,'',X.MODES[mode]);renderAll();
    try{if(mode==='train')await X.trainNext();else if(mode==='open')await X.openList();else await X.habLoad()}
    catch(e){X.t.err=e.message;X.t.loading=false;renderAll()}
  },
  side:c=>c==='white'?'beli':'crni',
  sideI:c=>c==='white'?'belim':'crnim',
  gref:g=>`${esc(g.opp)} (${g.opp_rating}) · ${g.date} · ${g.time_class}`,
  days:n=>n===1?'sutra':'za '+n+' dana',

  /* ---------------- brojač !! ---------------- */
  async brl(){
    try{const r=await api('/api/brilliant');X.t.brl=r;$('#brlN').innerHTML=r.count+(r.scanning?' <small>…</small>':'');
      if(X.t.brlOpen)X.brlRender();if(r.scanning)setTimeout(X.brl,4000)}catch(e){}
  },
  brlRender(){
    const p=$('#brlPop'),r=X.t.brl;if(!X.t.brlOpen||!r){p.hidden=true;return}
    const it=r.items.slice().sort((a,b)=>b.end_time-a.end_time);
    p.hidden=false;
    p.innerHTML=(r.scanning?`<div class="hint" style="padding:4px 8px">Još pregledam partije (${r.done}/${r.total})…</div>`:'')+
      (it.length?it.map(x=>`<button class="fi" data-gid="${x.gid}" data-ply="${x.ply}"${x.gid==null?' disabled':''}>${ico('brilliant',true)}<span class="mono">${x.move_no}. ${esc(x.san)}</span><span class="hint">${esc(x.opp)} · ${fmtDate(x.end_time)}${x.gid==null?' · samo na računaru':''}</span></button>`).join('')
        :'<div class="hint" style="padding:8px">Još nijedan. Računaju se potezi u kojima daješ materijal, a pozicija ostaje dobra.</div>');
  },

  /* ---------------- trening ---------------- */
  async trainNext(){
    X.t.loading=true;X.t.ans=null;X.t.note=null;renderPanel();
    const r=await api('/api/train/next'+(X.t.extra?'?extra=1':''));
    X.t.train=r;X.t.loading=false;
    if(r.card)X.free(r.card.fen,r.card.color==='black');else X.free(START_FEN,false);
    renderAll();
  },
  async trainAnswer(uci,giveup){
    const c=X.t.train.card;X.t.note='Stockfish proverava…';renderPanel();
    const r=await api('/api/train/answer?key='+encodeURIComponent(c.key)+(giveup?'&giveup=1':'&uci='+uci));
    if(!r.legal){X.t.note='Taj potez nije dozvoljen.';renderPanel();return}
    X.t.note=null;X.t.ans=r;X.t.train.stats=r.stats;
    const s=r.solution,a=[{uci:s.uci,c:'#c2412d'},{uci:s.best_uci,c:'#81b64c'}];
    if(r.try&&r.try.uci!==s.best_uci&&r.try.uci!==s.uci)a.push({uci:r.try.uci,c:'#5c8bb0'});
    S.free.arrows=a;renderAll();
  },
  trainPanel(){
    const t=X.t.train,st=t&&t.stats;
    if(X.t.loading||!t)return'<div class="card empty">Učitavam…</div>';
    let h=`<div class="card final"><div class="xhead"><span class="who">Trening iz tvojih partija</span><span class="hint">${st.seen} / ${st.total} viđeno</span></div>
      <div class="pills"><span class="pill">danas <b>${st.today}</b> (tačno ${st.today_ok})</span><span class="pill">čeka ponavljanje <b>${st.due}</b></span><span class="pill">naučeno <b>${st.learned}</b></span></div>${st.store_hint?'<div class="hint" style="margin-top:8px">Napredak se čuva samo u ovom pregledaču, a Safari ga briše ako sajt ne otvoriš 7 dana. Da ostane sačuvan, dodaj aplikaciju na početni ekran (Podeli → Dodaj na početni ekran) ili u Dock.</div>':''}`;
    const c=t.card;
    if(!c){
      h+=`<div class="bh" style="margin-top:10px">Za danas je gotovo.</div>
        <div class="bs">${t.next_due?'Sledeće ponavljanje: '+esc(t.next_due.split('-').reverse().join('.'))+'. ':''}Novih pozicija ima još ${t.new_left}.</div>
        <div class="cbtns">${t.new_left?'<button class="btn g" data-x="textra">Još novih pozicija</button>':''}</div></div>`;
      return h+X.trainMotifs();
    }
    const a=X.t.ans;
    h+=`<div class="hint" style="margin-top:10px">${c.kind==='due'?'Ponavljanje':'Nova pozicija'} · ${c.move_no}. potez · ${esc(c.phase)} · protiv ${X.gref(c.game)}</div>`;
    if(!a){
      h+=`<div class="bh" style="margin-top:6px">Ti si na potezu (${X.side(c.color)})</div>
        <div class="why">U partiji si ovde napravio grubu grešku. Nađi bolji potez: klikni figuru, pa polje. Računa se prvi pokušaj.</div>
        ${X.t.note?`<div class="hint" style="margin-top:8px">${esc(X.t.note)}</div>`:''}
        <div class="cbtns"><button class="btn" data-x="tgive">Pokaži rešenje</button></div></div>`;
      return h+X.trainMotifs();
    }
    const s=a.solution,tr=a.try;
    if(a.ok)h+=`<div class="verdict ok">${ico('best')}<span><b>Tačno.</b> ${esc(tr.san)}${tr.uci!==s.best_uci?' je dovoljno dobro; Stockfish bira '+esc(s.best_san):''}</span></div>`;
    else if(tr)h+=`<div class="verdict no">${ico('blunder')}<span><b>Nije to.</b> ${esc(tr.san)} gubi ${Math.round(tr.drop)}%${tr.uci===s.uci?' (isti potez kao u partiji)':''}</span></div>`;
    else h+=`<div class="verdict no">${ico('mistake')}<span>Rešenje</span></div>`;
    h+=`<div class="bs">Najbolje je <b class="good">${esc(s.best_san)}</b>. U partiji si odigrao <b>${esc(s.san)}</b>: ${pct(s.win_before)} → ${pct(s.win_after)}${s.spent!=null?' · potrošio si '+Math.round(s.spent)+' s':''}.</div>`;
    h+=s.motifs.map((x,i)=>`<div class="why ${i===0?'warn':''}"><b>${esc(x.title)}.</b> ${esc(x.what)}</div>`).join('');
    h+=X.seqRow('Bolja linija (klikni potez da ga vidiš na tabli)','best',s.best_seq)+X.seqRow('Tvoj potez iz partije i odgovor protivnika','ref',s.ref_seq);
    if(S.free.fen!==c.fen)h+=`<button class="resetpos" data-x="tpos">↺ Nazad na poziciju</button>`;
    h+=`<div class="hint" style="margin-top:8px">Ova pozicija se vraća ${X.days(a.days)}.</div>
      <div class="cbtns"><button class="btn g" data-x="tnext">Sledeća ▶</button>${c.game.gid!=null?`<button class="btn" data-x="game" data-gid="${c.game.gid}" data-ply="${c.ply+1}">Otvori partiju</button>`:''}</div></div>`;
    h+=`<div class="card"><h3>Pravilo za ovakve pozicije</h3><ul class="gen">${s.general.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;
    return h+tryCard()+X.chatCard()+X.trainMotifs();
  },
  trainMotifs(){
    const m=X.t.train.stats.motifs;if(!m.length)return'';
    return `<div class="card"><h3>Šta ti ide, a šta ne</h3><div class="hint">Uspeh iz prvog pokušaja po vrsti greške.</div>
      <table class="cnt" style="margin-top:6px">${m.map(x=>`<tr><td>${esc(x.title)}</td><td class="n2">${x.ok} / ${x.n}</td><td class="n2">${Math.round(100*x.ok/x.n)}%</td></tr>`).join('')}</table></div>`;
  },
  seqRow(label,key,seq){
    if(!seq||!seq.length)return'';
    return `<div class="lrow"><div class="hint">${label}</div><div class="chips">`+seq.map((s,i)=>
      `<button class="mvchip ${key==='best'?'gb':'rb'} ${S.free&&S.free.fen===s.fen?'on':''}" data-x="tline" data-key="${key}" data-i="${i}">${esc(s.san)}</button>`).join('')+`</div></div>`;
  },

  /* ---------------- otvaranja ---------------- */
  async openList(){X.t.loading=true;X.t.op=null;X.t.view=null;renderPanel();X.t.ops=await api('/api/openings');X.t.loading=false;X.free(START_FEN,false);renderAll()},
  async openDetail(id){X.t.loading=true;renderPanel();const d=await api('/api/opening?id='+id);X.t.op=d;X.t.view=null;X.t.loading=false;
    X.free(START_FEN,d.color==='black');renderAll()},
  tone:s=>s<40?'bad':s<50?'mid':'good',
  openPanel(){
    if(X.t.loading||!X.t.ops)return'<div class="card empty">Učitavam…</div>';
    if(X.t.op)return X.opDetail();
    const o=X.t.ops,row=x=>`<button class="opi ${X.tone(x.score)}" data-x="op" data-id="${x.id}">${x.priority?`<span class="pri">prvo ovo</span>`:''}<b>${esc(x.title)}</b>
      <small>${x.n} partija · ${x.w} pobeda, ${x.l} poraza${x.d?', '+x.d+' remi':''} · posle 12. poteza imaš ${x.after}%</small></button>`;
    let h=`<div class="card final"><div class="who">Otvaranja koja srećeš</div>
      <div class="bs">Za svako otvaranje koje su protivnici igrali protiv tebe: šta oni hoće, šta ti radiš i linija koju možeš da uvežbaš na tabli. Crveno su otvaranja u kojima uzimaš manje od 40% poena.</div>
      <div class="sech">Kad igraš belim</div><div class="oplist">${o.openings.filter(x=>x.color==='white').map(row).join('')}</div>
      <div class="sech">Kad igraš crnim</div><div class="oplist">${o.openings.filter(x=>x.color==='black').map(row).join('')}</div></div>`;
    if(o.repeated.length){
      const v=X.t.view&&X.t.view.type==='rep'?X.t.view.j:-1;
      h+=`<div class="card"><h3>Greške koje ponavljaš u otvaranju</h3><div class="hint">Ista pozicija, isti loš potez, više partija. Klikni da vidiš poziciju.</div>
        <div class="flist">${o.repeated.map((r,j)=>`<button class="fi ${j===v?'on':''}" data-x="rep" data-j="${j}"><span class="cnt">${r.count}×</span><span class="mono">${r.move_no}. ${esc(r.san)} → ${esc(r.best)}</span><span class="hint">−${Math.round(r.drop)}%</span></button>`).join('')}</div>
        ${v>=0?X.mistakeText(o.repeated[v],true):''}</div>`;
    }
    return h;
  },
  mistakeText(r,withOp){
    return `<div class="why warn">Kao ${X.side(r.color)}, ${r.move_no}. potez: odigrao si <b>${esc(r.san)}</b>${r.count>1?' ('+r.count+' puta) i u proseku izgubio':' i izgubio'} ${Math.round(r.drop)}%. Bolje je <b class="good">${esc(r.best)}</b> <span class="line">${esc(rest(r.best_line))}</span>.
      ${r.punish?`<br>Protivnik posle tvog poteza igra: <span class="line">${esc(r.punish)}</span>`:''}</div>
      ${withOp&&r.op?`<div class="cbtns"><button class="btn" data-x="op" data-id="${r.op}">Otvori lekciju za ovo otvaranje</button></div>`:''}`;
  },
  opDetail(){
    const d=X.t.op,v=X.t.view||{};
    if(v.type==='bot')return X.botPanel();
    let h=`<div class="card final"><button class="back" data-x="oplist">← Sva otvaranja</button>
      <div class="bh" style="margin-top:6px"><b>${esc(d.title)}</b></div>
      <div class="pills"><span class="pill">igraš <b>${X.sideI(d.color)}</b></span><span class="pill"><b>${d.n}</b> partija</span><span class="pill"><b>${d.w}</b> pobeda · <b>${d.l}</b> poraza${d.d?' · '+d.d+' remi':''}</span><span class="pill">posle 12. poteza <b>${d.after}%</b></span></div>
      <div class="sech">Šta protivnik hoće</div><div class="txt">${esc(d.them)}</div>
      <div class="sech">Tvoj plan</div><div class="txt">${esc(d.plan)}</div>
      ${d.watch.length?`<div class="sech">Na šta paziš</div><ul class="watch">${d.watch.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`:''}</div>`;
    if(d.line.length){
      const dr=v.type==='drill';
      h+=`<div class="card"><h3>Uzorna linija</h3>`;
      if(dr){
        h+=`<div class="hint">Odigraj svoje poteze na tabli. Protivnik odgovara sam.</div>
          <div class="chips" style="margin-top:6px">${d.line.map((s,i)=>i<v.i?`<span class="mvchip ${s.mine?'me':'op'} done">${s.side==='w'?s.no+'. ':''}${esc(s.san)}</span>`:'').join('')}</div>
          <div class="drillmsg ${v.cls||''}">${v.msg}</div>
          <div class="cbtns">${v.i<d.line.length?'<button class="btn" data-x="dhint">Pokaži potez</button>':''}<button class="btn" data-x="drill">Od početka</button><button class="btn" data-x="dstop">Završi vežbu</button></div>`;
      }else{
        h+=`<div class="hint">Zeleno su tvoji potezi. Klikni potez da vidiš poziciju.</div>
          <div class="chips" style="margin-top:6px">${d.line.map((s,i)=>`<button class="mvchip ${s.mine?'me':'op'} ${v.type==='line'&&v.i===i?'on':''}" data-x="lstep" data-i="${i}">${s.side==='w'?s.no+'. ':''}${esc(s.san)}</button>`).join('')}</div>
          <div class="cbtns"><button class="btn g" data-x="drill">Vežbaj liniju</button></div>`;
      }
      h+=`</div>`;
    }
    h+=`<div class="card"><h3>Igraj protiv bota</h3>
      <div class="hint">Bot igra protivnikovu stranu. U otvaranju bira poteze koje su tvoji protivnici stvarno igrali u ovim partijama, a kad izađete iz poznatih pozicija, nastavlja Stockfish. Svaki tvoj potez dobija ocenu.</div>
      <div class="sech">Jačina bota posle otvaranja</div>${X.levelBtns()}
      <div class="cbtns"><button class="btn g" data-x="bot">Počni partiju</button></div></div>`;
    if(d.mistakes.length){
      const j=v.type==='mis'?v.j:-1;
      h+=`<div class="card"><h3>Tvoje greške u ovom otvaranju</h3><div class="hint">Iz tvojih partija, prvih 15 poteza. Klikni da vidiš poziciju.</div>
        <div class="flist">${d.mistakes.map((r,k)=>`<button class="fi ${k===j?'on':''}" data-x="mis" data-j="${k}">${r.count>1?`<span class="cnt">${r.count}×</span>`:''}<span class="mono">${r.move_no}. ${esc(r.san)} → ${esc(r.best)}</span><span class="hint">−${Math.round(r.drop)}%</span></button>`).join('')}</div>
        ${j>=0?X.mistakeText(d.mistakes[j],false)+(d.mistakes[j].game.gid!=null?`<div class="cbtns"><button class="btn" data-x="game" data-gid="${d.mistakes[j].game.gid}" data-ply="${(d.mistakes[j].move_no-1)*2+(d.color==='white'?1:2)}">Otvori partiju</button></div>`:''):''}</div>`;
    }
    h+=`<div class="card"><h3>Kako ove partije najčešće počinju</h3>${d.starts.map(s=>`<div class="lv" style="cursor:default"><span class="pct">${s.n}×</span><span class="line">${esc(s.line)}</span></div>`).join('')}
      <div class="sech">Poslednje partije</div><div class="hint">Uz svaku partiju piše šta je protivnik igrao. „Vežbaj“ pokreće bota koji ponavlja njegove poteze iz te partije.</div>
      <div class="flist glist">${d.games.map((g,k)=>`<div class="grow"><button class="fi" data-x="game" data-gid="${g.gid}" data-ply="0"${g.gid==null?' disabled title="Ova partija nije pripremljena za veb verziju"':''}><span class="mi" style="background:${g.result==='W'?'#81b64c':g.result==='L'?'#fa412d':'#7d7b78'}">${g.result==='W'?'+':g.result==='L'?'−':'='}</span><span class="gtxt"><span class="mono">${esc(g.opp)}</span> <span class="hint">${g.date} · ${g.time_class}</span><small>${esc(g.opening||'')}</small><small class="line">${esc(g.first)}</small></span></button><button class="btn sm" data-x="botg" data-j="${k}">Vežbaj</button></div>`).join('')}</div></div>`;
    return h+tryCard()+X.chatCard();
  },
  drillStart(){
    const d=X.t.op;X.t.view={type:'drill',i:0,miss:0,msg:'Ti si na potezu.',cls:''};X.free(START_FEN,d.color==='black');X.drillAuto();
  },
  drillAuto(){ // odigraj protivnikove poteze dok ne dođe red na tebe
    const d=X.t.op,v=X.t.view;
    while(v.i<d.line.length&&!d.line[v.i].mine){const s=d.line[v.i];S.free.fen=s.fen;S.free.last=s.uci;v.i++}
    if(v.i>=d.line.length){v.msg='Linija je gotova. Sada znaš postavku: ponovi je još jednom, pa pogledaj svoje greške ispod.';v.cls='ok'}
    else if(v.i>0&&!v.cls)v.msg=`Protivnik je odigrao ${d.line[v.i-1].san}. Ti si na potezu.`;
    renderAll();
  },
  drillMove(uci){
    const d=X.t.op,v=X.t.view,s=d.line[v.i];if(!s)return;
    if(uci===s.uci||uci+'q'===s.uci){S.free.fen=s.fen;S.free.last=s.uci;S.free.arrows=[];v.i++;v.miss=0;v.cls='ok';v.msg=`Tačno: ${s.san}.`;
      renderAll();setTimeout(()=>{if(X.t.view===v){const was=v.i;X.drillAuto();if(v.i>was&&v.i<d.line.length){v.msg=`Tačno. Protivnik odgovara ${d.line[v.i-1].san}. Ti si na potezu.`;renderPanel()}}},450)}
    else{v.miss++;v.cls='no';v.msg=v.miss>=2?`Plan kaže ${s.san}. Odigraj ga na tabli.`:'To nije potez iz plana. Probaj ponovo.';
      if(v.miss>=2)S.free.arrows=[{uci:s.uci,c:'#81b64c'}];renderAll()}
  },

  /* ---------------- igra protiv bota ---------------- */
  LEVELS:[['easy','Lak'],['mid','Srednji'],['hard','Jak']],
  levelBtns(){return `<div class="levels">${X.LEVELS.map(l=>`<button class="${X.t.level===l[0]?'on':''}" data-x="blevel" data-l="${l[0]}">${l[1]}</button>`).join('')}</div>`},
  async botStart(pref){ // pref: partija čije poteze bot ponavlja, ili null
    const d=X.t.op;X.t.view={type:'bot',moves:[],hist:[],pref:pref||null,busy:false,over:null,err:null,src:null,last:null};
    X.free(START_FEN,d.color==='black');renderAll();
    if(d.color==='black')await X.botTurn(null);
  },
  async botTurn(uci){
    const d=X.t.op,v=X.t.view,fen=S.free.fen;if(v.busy||v.over)return;
    v.busy=true;v.err=null;if(uci)S.free.arrows=[{uci,c:'#5c8bb0'}];renderAll();
    let r;
    try{r=await api(`/api/bot?id=${d.id}&fen=${encodeURIComponent(fen)}&level=${X.t.level}${uci?'&uci='+uci:''}${v.pref?'&pref='+encodeURIComponent(v.pref.sans.join(' ')):''}`)}
    catch(e){if(X.t.view===v){v.busy=false;v.err='Greška: '+e.message;S.free.arrows=[];renderAll()}return}
    if(X.t.view!==v)return;
    v.busy=false;S.free.arrows=[];
    if(!r.legal){v.err='Taj potez nije dozvoljen. Proveri da li ti je kralj u šahu.';renderAll();return}
    v.hist.push({fen,last:S.free.last,n:v.moves.length,src:v.src,you:v.last});
    if(r.you){v.moves.push({san:r.you.san,mine:true,drop:r.you.drop});v.last=r.you}
    if(r.bot){v.moves.push({san:r.bot.san,mine:false});v.src=r.bot}
    S.free.fen=r.fen;S.free.last=r.bot?r.bot.uci:r.you.uci;v.over=r.over;renderAll();
  },
  botUndo(){
    const v=X.t.view,h=v.hist.pop();if(!h)return;
    v.moves.length=h.n;v.src=h.src;v.last=h.you;v.over=null;v.err=null;S.free.fen=h.fen;S.free.last=h.last;S.free.arrows=[];renderAll();
  },
  botPanel(){
    const d=X.t.op,v=X.t.view,min=d.color==='black'?1:0,y=v.last,b=v.src;
    const mine=v.moves.filter(m=>m.mine),bad=mine.filter(m=>m.drop>=10).length;
    let h=`<div class="card final"><button class="back" data-x="bstop">← Nazad na lekciju</button>
      <div class="bh" style="margin-top:6px"><b>Partija protiv bota</b></div>
      <div class="pills"><span class="pill">${esc(d.title)}</span><span class="pill">igraš <b>${X.sideI(d.color)}</b></span>${v.pref?`<span class="pill">bot ponavlja poteze: <b>${esc(v.pref.opp)}</b>, ${v.pref.date}</span>`:''}</div>
      <div class="sech">Jačina bota posle otvaranja</div>${X.levelBtns()}
      ${v.moves.length?`<div class="chips" style="margin-top:10px">${v.moves.map((m,i)=>`<span class="mvchip ${m.mine?(m.drop>=10?'rb':'me'):'op'}">${i%2===0?(i/2+1)+'. ':''}${esc(m.san)}</span>`).join('')}</div>`:''}`;
    if(y)h+=y.drop<5?`<div class="drillmsg ok">${ico(y.cls,true)} <b>${esc(y.san)}</b> je dobar potez.</div>`
      :`<div class="drillmsg no"><b>${esc(y.san)}</b> gubi ${Math.round(y.drop)}%. Bolje je <b class="good">${esc(y.best_san)}</b>. Klikni „Vrati potez“ i probaj ponovo.</div>`;
    if(b)h+=`<div class="drillmsg">Bot je odigrao <b>${esc(b.san)}</b>. ${b.src==='game'?'Isti potez je protivnik odigrao u toj partiji.':b.src==='book'?`Tako su tvoji protivnici igrali u ovoj poziciji (${b.n}×).`:b.src==='line'?'To je potez iz uzorne linije.':'Ovu poziciju nisi imao u svojim partijama, pa dalje igra Stockfish.'}</div>`;
    if(v.err)h+=`<div class="drillmsg no">${esc(v.err)}</div>`;
    if(v.over){const o=v.over;
      h+=`<div class="drillmsg ${o.winner===d.color?'ok':''}"><b>${o.kind==='mate'?(o.winner===d.color?'Mat. Pobedio si.':'Mat. Bot je pobedio.'):o.kind==='stalemate'?'Pat. Remi.':'Remi.'}</b> Tvojih poteza: ${mine.length}, od toga grešaka (pad 10% ili više): ${bad}.</div>`}
    else h+=`<div class="hint" style="margin-top:8px">${v.busy?'Bot razmišlja…':'Ti si na potezu: klikni figuru, pa polje.'}${mine.length?` Do sada grešaka: ${bad}.`:''}</div>`;
    h+=`<div class="cbtns"><button class="btn" data-x="bundo" ${v.busy||v.hist.length<=min?'disabled':''}>Vrati potez</button><button class="btn g" data-x="bagain">Nova partija</button><button class="btn" data-x="bstop">Završi</button></div></div>`;
    h+=`<div class="card"><h3>Tvoj plan</h3><div class="txt">${esc(d.plan)}</div>${d.watch.length?`<ul class="watch">${d.watch.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`:''}</div>`;
    return h+X.chatCard();
  },

  /* ---------------- navike ---------------- */
  async habLoad(){X.t.loading=true;renderPanel();X.t.hab=await api('/api/habits');X.t.loading=false;
    const f=X.t.hab.focus;if(f&&f.examples.length)X.showExample(0);else renderAll()},
  showExample(j){const f=X.t.hab.focus,e=f.examples[j];X.t.view={type:'ex',j};X.free(e.fen,e.game.color==='black',{arrows:X.redGreen(e)});renderAll()},
  habPanel(){
    const d=X.t.hab;if(X.t.loading||!d)return'<div class="card empty">Učitavam…</div>';
    let h='';const f=d.focus;
    if(f){
      const j=X.t.view&&X.t.view.type==='ex'?X.t.view.j:-1;
      h+=`<div class="card focus"><div class="who" style="color:var(--orange)">Jedan fokus za sledećih 10 partija</div>
        <div class="big">${esc(f.title)}</div>
        <div class="bs">U poslednjih ${f.games} partija ovo ti se desilo ${f.count} puta, oko ${String(f.per10).replace('.',',')} na 10 partija. Cilj: najviše <b>${f.target}</b> u sledećih 10.</div>
        <div class="why">${esc(f.rule)}</div>
        <div class="sech">Primeri iz tvojih partija</div>
        <div class="flist">${f.examples.map((e,k)=>`<button class="fi ${k===j?'on':''}" data-x="ex" data-j="${k}"><span class="mono">${e.move_no}. ${esc(e.san)} → ${esc(e.best)}</span><span class="hint">${esc(e.game.opp)} · ${e.game.date}</span></button>`).join('')}</div>
        <div class="cbtns"><button class="btn g" data-x="totrain">Vežbaj ovakve pozicije</button></div></div>`;
    }
    const t=d.trend,mx=Math.max(1,...t.rows.flatMap(r=>r.counts));
    h+=`<div class="card"><h3>Vrste grešaka kroz vreme</h3><div class="hint">Velike greške po grupama od ${t.window} partija. Desno su najnovije.</div>
      <table class="trend"><tr><th></th>${t.labels.map(l=>`<th>do ${l}</th>`).join('')}</tr>
      ${t.rows.map(r=>`<tr class="${f&&r.key===f.key?'foc':''}"><td>${esc(r.title)}</td>${r.counts.map(c=>`<td class="c" style="background:rgba(250,65,45,${(c/mx*.75).toFixed(2)})">${c}</td>`).join('')}</tr>`).join('')}</table></div>`;
    h+=`<div class="card"><h3>Navike</h3><div class="hint">Iz poslednjih ${d.habits.games} partija.</div></div>`;
    h+=d.habits.cards.map(c=>`<div class="card hab ${c.tone}"><span class="hv">${esc(c.value)}</span><h3>${esc(c.title)}</h3><div class="bs">${esc(c.detail)}</div><div class="why">${esc(c.rule)}</div></div>`).join('');
    return h;
  },

  /* ---------------- pitaj trenera ---------------- */
  chatCtx(){
    // pitanje se uvek odnosi na poziciju u kojoj se bira potez
    if(S.mode==='train'){const c=X.t.train&&X.t.train.card,a=X.t.ans;if(!c||!a)return null;const s=a.solution;
      return{key:'t|'+c.key,fen:c.fen,label:`pozicija iz treninga, ${c.move_no}. potez`,ctx:{who:`ciki_sigma igra ${X.sideI(c.color)} figurama`,game:`protiv ${c.game.opp} (${c.game.opp_rating}), ${c.game.time_class}`,
        played:s.san,best:`${s.best_san} (linija: ${s.best_seq.map(x=>x.san).join(' ')})`,change:`${pct(s.win_before)} → ${pct(s.win_after)}`,refutation:s.ref_seq.slice(1).map(x=>x.san).join(' '),
        motif:s.motifs.map(m=>m.title+': '+m.what).join(' '),note:a.try?`U treningu je sada probao ${a.try.san} (${a.ok?'prihvaćeno':'gubi '+Math.round(a.try.drop)+'%'}).`:''}}}
    if(S.mode==='open'){const d=X.t.op;if(!d||!S.free)return null;
      return{key:'o|'+d.id+'|'+S.free.fen,fen:S.free.fen,label:'pozicija na tabli',ctx:{who:`ciki_sigma igra ${X.sideI(d.color)} figurama`,note:`Lekcija o otvaranju: ${d.title}. Plan iz lekcije: ${d.plan}`+(X.t.view&&X.t.view.type==='bot'?` Trenutno vežba partiju protiv bota; odigrano do sada: ${X.t.view.moves.map(m=>m.san).join(' ')}.`:'')}}}
    if(S.mode==='hab'||!S.cur)return null;
    let k=S.mode==='final'?(FI()[S.fi]?FI()[S.fi].k:-1):S.p-1;if(k<0)return null;
    const m=S.cur.plies[k],mine=isMine(m),s=S.cur.summary,e=S.cur.final.find(x=>x.k===k),sp=S.cur.spent?S.cur.spent[k]:null;
    return{key:'g|'+S.gid+'|'+k,fen:m.fen,label:`pozicija pre poteza ${m.move_no}${m.side==='w'?'.':'...'} ${m.san}`,
      ctx:{who:`ciki_sigma igra ${X.sideI(S.cur.color)} figurama; na potezu je ${mine?'on':'protivnik'}`,game:`protiv ${s.opp} (${s.opp_rating}), ${s.time_class}, ${S.cur.op_title||s.opening}`,
        played:`${m.san} (${mine?'odigrao ciki_sigma':'odigrao protivnik'}, ocena: ${INFO[m.cls].t})`,best:`${m.best_san||'-'} (linija: ${m.best_line||'-'})`,
        change:`${pct(m.win_before)} → ${pct(m.win_after)} za igrača koji je odigrao potez`,refutation:m.refutation?m.refutation.line:'',
        motif:e?e.motifs.map(x=>x.title+': '+x.what).join(' '):'',time:m.clock!=null?`na satu ${fmtClock(m.clock)}${sp!=null?', na potez potrošeno '+Math.round(sp)+' s':''}`:''}};
  },
  chatCard(){
    const c=X.chatCtx();if(!c)return'';
    const msgs=X.t.chat[c.key]||[];
    const quick=S.mode==='open'?['Šta je plan u ovoj poziciji?','Koji potez je ovde najbolji i zašto?']:['Zašto je to najbolji potez?','Zašto moj potez ne valja?','Šta je plan u ovoj poziciji?'];
    return `<div class="card chat"><h3>Pitaj trenera</h3><div class="hint">Pitanje se odnosi na: ${esc(c.label)}. Stockfish prvo oceni sve poteze, pa trener objasni rečima.</div>
      ${msgs.length?`<div class="msgs" id="msgs">${msgs.map(m=>`<div class="msg ${m.role==='user'?'u':m.err?'a err':'a'}">${m.html||esc(m.text)}</div>`).join('')}${X.t.asking?'<div class="msg a hint">Trener razmišlja… (obično 10 do 20 sekundi)</div>':''}</div>`:(X.t.asking?'<div class="msgs"><div class="msg a hint">Trener razmišlja… (obično 10 do 20 sekundi)</div></div>':'')}
      <div class="quick">${quick.map(q=>`<button data-x="cq">${q}</button>`).join('')}</div>
      <textarea id="chatIn" placeholder="Na primer: šta ako uzmem pešaka na e5?" ${X.t.asking?'disabled':''}>${esc(X.t.draft)}</textarea>
      <div class="cbtns"><button class="btn g" data-x="csend" ${X.t.asking?'disabled':''}>Pitaj</button>${msgs.length?'<button class="btn" data-x="cclear">Obriši razgovor</button>':''}</div></div>`;
  },
  CHAT_ERR:{
    login:'Trener još nije prijavljen na tvoj Claude nalog. Uradi ovo jednom: u folderu Šah trenera dvoklikni <code>prijava_trener.command</code>, prijavi se u browseru svojim Claude nalogom, pa ovde pitaj ponovo. Koristi se tvoja pretplata, bez dodatne naplate.',
    missing:'Nisam našao Claude Code na ovom računaru. Instaliraj Claude desktop aplikaciju ili Claude Code, pa pokreni <code>prijava_trener.command</code>.',
    timeout:'Trener nije odgovorio na vreme. Probaj ponovo.',
    limit:'Dostignut je limit tvoje Claude pretplate. Probaj kasnije.',
    static:'Pitaj trenera radi samo u verziji na tvom računaru (pokreni_pregled), jer koristi tvoju Claude pretplatu. U veb verziji isprobaj potez na tabli: Stockfish ga odmah ocenjuje.',
    empty:'Upiši pitanje.'},
  async chatSend(q){
    const c=X.chatCtx();q=(q||X.t.draft).trim();if(!c||!q||X.t.asking)return;
    const msgs=X.t.chat[c.key]=X.t.chat[c.key]||[];
    const history=msgs.filter(m=>!m.err).map(m=>({role:m.role,text:m.text}));
    msgs.push({role:'user',text:q});X.t.draft='';X.t.asking=true;renderPanel();X.chatScroll();
    let r;
    if(window.STATIC_API)r={error:'static'};else
    try{const res=await fetch('api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({fen:c.fen,question:q,ctx:c.ctx,history})});r=await res.json()}
    catch(e){r={error:'failed',detail:'pregledač ne radi u pozadini'}}
    X.t.asking=false;
    if(r.answer)msgs.push({role:'assistant',text:r.answer});
    else msgs.push({role:'assistant',err:true,text:'',html:X.CHAT_ERR[r.error]||('Greška: '+esc(r.detail||r.error||'nepoznato'))});
    renderPanel();X.chatScroll();
  },
  chatScroll(){const m=$('#msgs');if(m)m.scrollTop=m.scrollHeight;const p=$('.chat');if(p&&X.t.asking)p.scrollIntoView({block:'nearest'})},

  /* ---------------- zajedničko ---------------- */
  panel(){
    if(X.t.err)return`<div class="card empty">Greška: ${esc(X.t.err)}</div>`;
    return S.mode==='train'?X.trainPanel():S.mode==='open'?X.openPanel():X.habPanel();
  },
  bars(){
    const lab=S.mode==='train'?'Trening':S.mode==='open'?(X.t.op?X.t.op.title:'Otvaranja'):'Navike';
    const turn=parseFen(S.free.fen).turn==='w'?'beli':'crni';
    $('#pTop').innerHTML=`<div class="pbar"><div class="pn"><b>${esc(lab)}</b></div></div>`;
    $('#pBot').innerHTML=`<div class="pbar"><div class="pn"><span>Na potezu je ${turn}.</span></div></div>`;
  },
  async click(sq){ // izbor poteza na tabli u posebnim režimima
    const{map,turn}=parseFen(S.free.fen),pc=map[sq],mineP=pc&&((pc===pc.toUpperCase())===(turn==='w'));
    if(!S.sel){if(mineP){S.sel=sq;renderBoard()}return}
    if(sq===S.sel){S.sel=null;renderBoard();return}
    if(mineP){S.sel=sq;renderBoard();return}
    const uci=S.sel+sq;S.sel=null;renderBoard();
    try{
      if(S.mode==='train'&&X.t.train&&X.t.train.card&&!X.t.ans&&S.free.fen===X.t.train.card.fen){await X.trainAnswer(uci);return}
      if(S.mode==='open'&&X.t.view&&X.t.view.type==='drill'){X.drillMove(uci);return}
      if(S.mode==='open'&&X.t.view&&X.t.view.type==='bot'){await X.botTurn(uci);return}
      if(S.mode==='hab')return;
      const fen=S.free.fen;S.tryRes='loading';renderPanel();
      const r=await api('/api/try?fen='+encodeURIComponent(fen)+'&uci='+uci);
      if(!S.free||S.free.fen!==fen)return;S.tryRes=r;
      S.free.arrows=r.legal?[{uci:r.uci,c:'#5c8bb0'}].concat(r.best_uci&&r.best_uci!==r.uci?[{uci:r.best_uci,c:'#81b64c'}]:[]):[];
      renderBoard();renderPanel();
    }catch(e){S.tryRes=null;X.t.note='Greška: '+e.message;renderPanel()}
  },
  handle(e){ // klikovi u desnom panelu; vraća true ako je obrađen
    const a=e.target.closest('[data-x]');if(!a)return false;
    const x=a.dataset.x,run=p=>p.catch(err=>{X.t.err=err.message;X.t.loading=false;renderAll()});
    if(x==='tnext')run(X.trainNext());
    else if(x==='textra'){X.t.extra=true;run(X.trainNext())}
    else if(x==='tgive')run(X.trainAnswer(null,true));
    else if(x==='tpos'){const c=X.t.train.card,s=X.t.ans.solution;S.free.fen=c.fen;S.free.last=null;S.tryRes=null;S.free.arrows=[{uci:s.uci,c:'#c2412d'},{uci:s.best_uci,c:'#81b64c'}];renderAll()}
    else if(x==='tline'){const s=X.t.ans.solution,st=(a.dataset.key==='best'?s.best_seq:s.ref_seq)[+a.dataset.i];S.free.fen=st.fen;S.free.last=st.uci;S.free.arrows=[];S.tryRes=null;renderAll()}
    else if(x==='game'){const g=+a.dataset.gid,p=+a.dataset.ply;if(isNaN(g))return true;X.leave(true);openGame(g,p)} // gid je null samo u veb verziji, za partiju bez fajla
    else if(x==='op'){if(S.mode!=='open'){S.mode='open';history.replaceState(null,'',X.MODES.open);if(!X.t.ops)api('/api/openings').then(o=>{X.t.ops=o})}run(X.openDetail(a.dataset.id))}
    else if(x==='oplist'){X.t.op=null;X.t.view=null;X.free(START_FEN,false);renderAll()}
    else if(x==='rep'||x==='mis'){const j=+a.dataset.j,r=(x==='rep'?X.t.ops.repeated:X.t.op.mistakes)[j];X.t.view={type:x,j};X.free(r.fen,r.color==='black',{arrows:X.redGreen(r)});renderAll()}
    else if(x==='lstep'){const i=+a.dataset.i,s=X.t.op.line[i];X.t.view={type:'line',i};S.free.fen=s.fen;S.free.last=s.uci;S.free.arrows=[];S.tryRes=null;renderAll()}
    else if(x==='drill')X.drillStart();
    else if(x==='dstop'){X.t.view=null;X.free(START_FEN,X.t.op.color==='black');renderAll()}
    else if(x==='dhint'){const v=X.t.view,s=X.t.op.line[v.i];if(s){S.free.arrows=[{uci:s.uci,c:'#81b64c'}];v.msg=`Plan kaže ${s.san}. Odigraj ga na tabli.`;v.cls='';renderAll()}}
    else if(x==='bot')run(X.botStart(null));
    else if(x==='botg')run(X.botStart(X.t.op.games[+a.dataset.j]));
    else if(x==='bagain')run(X.botStart(X.t.view.pref));
    else if(x==='bundo')X.botUndo();
    else if(x==='bstop'){X.t.view=null;X.free(START_FEN,X.t.op.color==='black');renderAll()}
    else if(x==='blevel'){X.t.level=a.dataset.l;try{localStorage.setItem('botLevel',X.t.level)}catch(e){}renderPanel()}
    else if(x==='ex')X.showExample(+a.dataset.j);
    else if(x==='totrain'){S.mode='normal';X.go('train')}
    else if(x==='cq')X.chatSend(a.textContent);
    else if(x==='csend')X.chatSend();
    else if(x==='cclear'){const c=X.chatCtx();if(c)delete X.t.chat[c.key];renderPanel()}
    return true;
  },
  /* ---------------- objava na veb (samo u verziji na računaru) ---------------- */
  pubInit(){
    const b=$('#bPublish'),m=$('#pubMsg');if(!b)return;
    if(window.STATIC_API){b.hidden=true;m.hidden=true;return}
    b.onclick=async()=>{
      b.disabled=true;m.textContent='Počinjem…';X.t.pubRan=true;
      try{const r=await fetch('api/publish',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});X.pubShow(await r.json())}
      catch(e){m.textContent='Greška: pregledač ne radi u pozadini.';b.disabled=false}
    };
    api('/api/publish/status').then(s=>{if(s.running){X.t.pubRan=true;X.pubShow(s)}}).catch(()=>{});
  },
  pubShow(s){
    const b=$('#bPublish'),m=$('#pubMsg');
    if(s.running){
      b.disabled=true;m.textContent=s.step+(s.total?` (${s.done}/${s.total})`:'');
      clearTimeout(X.t.pubT);X.t.pubT=setTimeout(()=>api('/api/publish/status').then(X.pubShow).catch(()=>{b.disabled=false}),1500);return}
    b.disabled=false;
    if(s.error){m.textContent='Nije objavljeno. '+s.error;return}
    if(!s.result){m.textContent='';return}
    m.innerHTML=esc(s.result)+(s.url?` <a href="${esc(s.url)}" target="_blank" rel="noopener">Otvori veb verziju</a>`:'');
    if(X.t.pubRan){X.t.pubRan=false; // stigle su nove partije: osveži listu (ID-jevi se pomeraju)
      api('/api/games').then(g=>{S.games=g;if(S.cur){const c=g.find(x=>x.end_time===S.cur.summary.end_time&&x.opp===S.cur.summary.opp);S.gid=c?c.id:null}renderGames();X.brl()}).catch(()=>{})}
  },
  navRender(){ // dugme „Alati“ pokazuje koji je alat otvoren
    const n={train:'Trening',open:'Otvaranja',hab:'Navike'}[S.mode];
    $('#toolLab').textContent=n?'Alati: '+n:'Alati';$('#bTools').classList.toggle('on',!!n);$('#bToolBack').hidden=!n;
  },
  redGreen:r=>[{uci:r.uci,c:'#c2412d'},{uci:r.best_uci,c:'#81b64c'}], // crvena: odigrano, zelena: najbolje
  key(e){
    if(e.key==='Escape'){X.leave();return}
    if(S.mode==='train'&&(e.key==='Enter'||e.key==='ArrowRight')&&(X.t.ans||!X.t.train||!X.t.train.card)){if(X.t.ans)X.trainNext();e.preventDefault()}
    else if(e.key==='f'||e.key==='F'){S.flip=!S.flip;renderAll()}
  },
  init(){
    const menu=o=>{$('#toolMenu').hidden=!o;$('#bTools').setAttribute('aria-expanded',o?'true':'false')};
    $('#bTools').onclick=e=>{e.stopPropagation();menu($('#toolMenu').hidden)};
    document.addEventListener('pointerdown',e=>{if(!e.target.closest('.toolwrap'))menu(false)}); // pointerdown, ne click: iOS ne šalje click za dodir na prazno mesto
    document.addEventListener('keydown',e=>{if(e.key==='Escape')menu(false)});
    const pick=m=>()=>{menu(false);if(S.mode!==m)X.go(m)};
    $('#bTrain').onclick=pick('train');$('#bOpen').onclick=pick('open');$('#bHab').onclick=pick('hab');
    $('#bToolBack').onclick=()=>{menu(false);X.leave()};
    $('#bBrl').onclick=e=>{e.stopPropagation();X.t.brlOpen=!X.t.brlOpen;X.brlRender()};
    $('#brlPop').onclick=e=>{const b=e.target.closest('.fi');if(!b||isNaN(+b.dataset.gid))return;X.t.brlOpen=false;X.brlRender();X.leave(true);if(S.mode==='final'){S.mode='normal';history.replaceState(null,'',location.pathname)}openGame(+b.dataset.gid,+b.dataset.ply)};
    document.addEventListener('pointerdown',e=>{if(X.t.brlOpen&&!e.target.closest('.brlwrap')){X.t.brlOpen=false;X.brlRender()}});
    $('#panel').addEventListener('input',e=>{if(e.target.id==='chatIn')X.t.draft=e.target.value});
    $('#panel').addEventListener('keydown',e=>{if(e.target.id==='chatIn'&&e.key==='Enter'&&!e.shiftKey){e.preventDefault();X.chatSend()}});
    try{const l=localStorage.getItem('botLevel');if(l&&X.LEVELS.some(x=>x[0]===l))X.t.level=l}catch(e){}
    X.pubInit();
    X.brl();
    const m=Object.keys(X.MODES).find(k=>X.MODES[k]===location.hash);
    if(m){S.mode='normal';X.go(m)}
  }
};
