(() => {
 const cfg=document.getElementById('exam-config'); if(!cfg)return;
 const attempt=cfg.dataset.attempt, panes=[...document.querySelectorAll('.question-pane')], nums=[...document.querySelectorAll('.q-number')];
 let index=0, ended=false, saving=Promise.resolve();
 const timer=document.getElementById('timer'), end=new Date(timer.dataset.ends);
 const fmt=n=>String(n).padStart(2,'0');
 function updateCount(){let n=panes.filter(p=>p.querySelector('input:checked')).length;document.getElementById('answered-count').textContent=n;}
 function show(i){index=Math.max(0,Math.min(i,panes.length-1));panes.forEach((p,j)=>p.style.display=j===index?'block':'none');nums.forEach((b,j)=>b.classList.toggle('current',j===index));document.getElementById('q-counter').textContent=`QUESTION ${index+1} OF ${panes.length}`;document.getElementById('prev').disabled=index===0;document.getElementById('next').textContent=index===panes.length-1?'Review answers':'Save & next →';document.querySelector('.marks').textContent=(panes[index].dataset.marks||'1')+' MARKS';}
 async function save(p){const input=p.querySelector('input:checked');const qid=p.dataset.qid;const answer=input?input.value:'';const res=await fetch(`/api/attempt/${attempt}/answer`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question_id:Number(qid),answer})});if(res.status===410){await terminate('Time limit reached');return;}if(!res.ok)throw new Error('Unable to save answer');}
 panes.forEach((p,i)=>p.querySelectorAll('input').forEach(input=>input.addEventListener('change',()=>{p.querySelectorAll('.option').forEach(o=>o.classList.toggle('selected',o.contains(input)&&input.checked));nums[i].classList.add('done');updateCount();saving=saving.then(()=>save(p)).catch(console.error);})));
 nums.forEach(b=>b.addEventListener('click',()=>show(Number(b.dataset.index))));
 document.getElementById('prev').addEventListener('click',()=>show(index-1));
 document.getElementById('next').addEventListener('click',()=>show(index+1));
 document.getElementById('submit-form').addEventListener('submit',async e=>{if(!confirm('Submit your examination now? You cannot change answers afterwards.')){e.preventDefault();return;}e.preventDefault();await saving;e.target.submit();});
 async function terminate(reason){if(ended)return;ended=true;try{await saving;await fetch(`/api/attempt/${attempt}/terminate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});}finally{window.location.href=`/result/${attempt}`;}}
 let lastBlur=0;
 document.addEventListener('visibilitychange',()=>{if(document.hidden)terminate('Browser tab hidden or application switched');});
 window.addEventListener('blur',()=>{lastBlur=Date.now();setTimeout(()=>{if(!document.hasFocus()&&!ended)terminate('Examination window lost focus');},350);});
 window.addEventListener('beforeunload',e=>{if(!ended){e.preventDefault();e.returnValue='Your examination may be terminated if you leave this page.';}});
 function tick(){const ms=end-new Date();if(ms<=0){timer.querySelector('strong').textContent='00:00';terminate('Time limit reached');return;}const sec=Math.floor(ms/1000);timer.querySelector('strong').textContent=`${fmt(Math.floor(sec/60))}:${fmt(sec%60)}`;}
 show(0);updateCount();tick();setInterval(tick,500);
})();
