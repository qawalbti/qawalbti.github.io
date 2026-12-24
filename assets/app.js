(function(){
  var grid=document.getElementById('grid');
  if(!grid) return;
  var cards=[].slice.call(grid.querySelectorAll('.card'));
  var q=document.getElementById('q'), chips=[].slice.call(document.querySelectorAll('.chip'));
  var count=document.getElementById('count'), empty=document.getElementById('empty');
  var total=cards.length, cat='all';
  function norm(s){
    return (s||'').toLowerCase()
      .replace(/[\u064B-\u0652\u0670\u0640\u06D6-\u06ED]/g,'')
      .replace(/[\u0623\u0625\u0622\u0671]/g,'\u0627')
      .replace(/\u0649/g,'\u064A').replace(/\u0629/g,'\u0647')
      .replace(/[\u0624]/g,'\u0648').replace(/[\u0626]/g,'\u064A')
      .replace(/\s+/g,' ').trim();
  }
  function loose(s){ return s.replace(/[\u0627\u0648\u064A]/g,'').replace(/\s+/g,''); }
  cards.forEach(function(c){ c._s=norm(c.getAttribute('data-s')); c._l=loose(c._s); });
  function apply(){
    var term=norm(q?q.value:'');
    var words=term?term.split(' ').filter(Boolean):[];
    var lwords=words.map(loose).filter(Boolean);
    var shown=0, looseMode=false;
    function pass(useLoose){
      shown=0;
      cards.forEach(function(c){
        var okCat = (cat==='all' || c.getAttribute('data-cat')===cat);
        var hay = useLoose? c._l : c._s;
        var okQ = useLoose
          ? lwords.every(function(w){ return hay.indexOf(w)>-1; })
          : words.every(function(w){ return hay.indexOf(w)>-1; });
        var ok = okCat && okQ;
        c.style.display = ok?'':'none';
        if(ok) shown++;
      });
      return shown;
    }
    pass(false);
    if(shown===0 && lwords.length){ pass(true); looseMode = shown>0; }
    if(count) count.innerHTML = shown===total
      ? 'الكل: <b>'+total+'</b> منتج'
      : 'النتايج: <b>'+shown+'</b> من '+total;
    if(empty) empty.classList.toggle('show', shown===0);
    try{
      var u=new URL(location.href);
      if(cat==='all'){u.searchParams.delete('cat')}else{u.searchParams.set('cat',cat)}
      if(term){u.searchParams.set('q',q.value.trim())}else{u.searchParams.delete('q')}
      history.replaceState(null,'',u);
    }catch(e){}
  }
  chips.forEach(function(ch){
    ch.addEventListener('click',function(){
      cat=ch.getAttribute('data-cat');
      chips.forEach(function(c){ c.setAttribute('aria-pressed', c===ch?'true':'false'); });
      apply();
    });
  });
  if(q){
    var t;
    q.addEventListener('input',function(){ clearTimeout(t); t=setTimeout(apply,120); });
    q.addEventListener('search',apply);
  }
  // deep link: ?cat=&q=
  try{
    var p=new URLSearchParams(location.search);
    var c0=p.get('cat'), q0=p.get('q');
    if(c0){
      var m=chips.filter(function(c){return c.getAttribute('data-cat')===c0})[0];
      if(m){cat=c0;chips.forEach(function(c){c.setAttribute('aria-pressed', c===m?'true':'false')})}
    }
    if(q0&&q){q.value=q0}
  }catch(e){}
  apply();
})();
