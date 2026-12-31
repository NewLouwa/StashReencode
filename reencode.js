(() => {
function estimate(scenes) {
  const groups = new Map(), rows = [];
  for (const scene of scenes) {
    const f = scene.files[0];
    if (!f) continue;
    const {width:w,height:h,duration:d,video_codec:codec} = f;
    const size = Number(f.size), br = Number(f.bit_rate) || (d ? size*8/d : 0);
    const lines = w && h ? Math.max(Math.min(w,h),Math.round(Math.max(w,h)*9/16)) : w||h||0;
    const bucket = [4000,2600,2000,1300,1000,700,460,0].find(x=>lines>=x);
    const efficient = /^(hevc|h265|av1)$/i.test((codec||'').trim());
    if (!groups.has(bucket)) groups.set(bucket,{all:[],fast:[]});
    const group = groups.get(bucket);
    if (br && lines) {
      group.all.push(br);
      if (efficient) group.fast.push(br);
    }
    if (d && size) rows.push({scene,f,size,br,group,efficient,lines});
  }
  const median = a => a.sort((x,y)=>x-y)[Math.floor(a.length/2)] || 0;
  for (const g of groups.values()) {
    g.mid = median(g.all);
    g.target = g.fast.length>=5 ? median(g.fast) : g.mid/2;
  }
  for (const r of rows) {
    const g = r.group;
    r.gain = r.lines ? Math.max(0,r.size-r.f.duration*g.target/8) : 0;
    r.hog = r.size>=1e9 && g.all.length>=10 && r.br>2.5*g.mid && r.gain>0;
  }
  return rows.filter(r=>!r.efficient || r.hog).sort((x,y)=>y.gain-x.gain);
}

if (typeof window==='undefined') module.exports=estimate;
else (() => {
  const api=window.PluginApi, R=api.React, {Bootstrap,ReactRouterDOM}=api.libraries;
  const h=R.createElement, state=R.useState, route='/reencode';
  async function query(query,variables={}) {
    const res=await fetch('/graphql',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query,variables})});
    const data=await res.json();
    if(data.errors || !data.data) throw Error(data.errors?.[0]?.message || res.status);
    return data.data;
  }
  function Containers({t,lang}){
    const [data,setData]=state(null), [offline,setOffline]=state(false);
    R.useEffect(()=>{
      let closed=false,timer;
      async function refresh(){
        try{
          const d=await query('mutation($a:Map!){runPluginOperation(plugin_id:"reencode",args:$a)}',{a:{action:'containers'}});
          if(!closed){setData(d.runPluginOperation);setOffline(false)}
        }catch(e){if(!closed)setOffline(true)}
        if(!closed)timer=setTimeout(refresh,20000);
      }
      refresh();
      return ()=>{closed=true;clearTimeout(timer)};
    },[]);
    const labels={encode:t('Encoding','Encodage'),verify:t('Checking SSIM','Contrôle SSIM'),
      queued:t('Queued','En attente'),starting:t('Starting','Démarrage'),finalize:t('Finalizing','Finalisation'),
      done:t('Completed','Terminé'),error:t('Failed','Échec'),skipped:t('Not kept','Non conservé'),stopped:t('Stopped','Arrêté')};
    function duration(s){
      const m=Math.ceil(s/60);
      return !m?'< 1 min':(m>=60?Math.floor(m/60)+' h ':'')+(m%60)+' min';
    }
    const pct=n=>n.toLocaleString(lang,{maximumFractionDigits:1})+' %';
    return h(R.Fragment,null,
      offline&&h('p',{role:'alert'},t('Container tracking unavailable','Suivi des conteneurs indisponible')),
      data?.batches?.map(b=>{
        const active=b.rows.some(x=>['starting','encode','verify','finalize','queued'].includes(x.phase));
        const stale=offline||data.now-b.at>90;
        const remaining=b.rows.filter(x=>['encode','queued','verify','starting','finalize'].includes(x.phase));
        const known=remaining.every(x=>(x.eta??x.estimate)!=null);
        const eta=remaining.reduce((total,x)=>total+(x.eta??x.estimate??0),0);
        const weight=b.rows.reduce((a,x)=>a+x.work,0);
        const percent=b.rows.reduce((a,x)=>a+x.work*(['done','verify','finalize','skipped','error'].includes(x.phase)?100:x.percent),0)/weight;
        return h('section',{key:b.name,className:'card p-3 mb-3',id:b.name},
          h('div',{className:'d-flex flex-wrap justify-content-between align-items-baseline'},
            h('h4',null,t('Container jobs','Encodages du conteneur')),
            h('small',null,b.name+' · CRF '+b.crf+' · '+t('Updated ','Actualisé à ')+new Date(b.at*1000).toLocaleTimeString(lang))),
          active&&stale?h('p',{className:'text-warning'},t('Last known progress · updates interrupted','Dernier état connu · suivi interrompu')):
            active&&h('p',null,t('Batch encoding ≈ ','Encodage du lot ≈ ')+pct(percent)+
              (known?' · ≈ '+duration(eta)+t(' remaining, excluding future SSIM checks',' restantes, hors futurs contrôles SSIM'):''),
              h('small',{className:'d-block'},t('Estimate weighted by pixels and frames. Refreshes every 20 s.','Estimation pondérée par résolution et nombre d’images. Actualisation toutes les 20 s.'))),
          b.rows.map(x=>h('div',{key:x.id,className:'border-top py-2'},
            h('div',{className:'d-flex flex-wrap justify-content-between align-items-center'},
              h('span',null,h('a',{href:'/scenes/'+x.id},'#'+x.id),' · '+x.width+'×'+x.height+' · '+(x.size/1e9).toLocaleString(lang,{maximumFractionDigits:2})+t(' GB',' Go')),
              h('span',null,labels[x.phase]+' · '+(x.basis==='bytes'?'≈ ':'')+pct(x.percent),
                !stale&&x.eta!=null?' · ≈ '+duration(x.eta)+t(' left in this step',' restantes sur cette étape'):'',
                !stale&&x.estimate!=null?t(' · Expected runtime ≈ ',' · Durée estimée ≈ ')+duration(x.estimate):'',
                x.ssim!=null?' · SSIM '+x.ssim:'',x.saving!=null?t(' · Savings ',' · Gain ')+pct(x.saving):'')),
            h('progress',{value:x.percent,max:100,'aria-label':'#'+x.id+' '+labels[x.phase],style:{width:'100%',height:'12px',accentColor:x.phase==='error'?'#d85a57':'var(--ember, #25a08d)'}}))));
      }));
  }
  function Review({t,lang,bytes}){
    const [view,setView]=state(null), [edit,setEdit]=state(null), [clip,setClip]=state(null),
      [pending,setPending]=state(''), [notice,setNotice]=state(''), [error,setError]=state('');
    async function call(op,options={}){
      const data=await query('mutation($a:Map!){runPluginOperation(plugin_id:"reencode",args:$a)}',
        {a:{action:'review',op,...options}});
      return data.runPluginOperation;
    }
    R.useEffect(()=>{
      let stopped=false,timer;
      async function refresh(){
        try{
          const data=await call('list');
          if(!stopped)setView(data);
        }catch(e){if(!stopped)setView(old=>old&&({...old,stale:true}))}
        if(!stopped)timer=setTimeout(refresh,4000);
      }
      refresh();return ()=>{stopped=true;clearTimeout(timer)};
    },[]);
    R.useEffect(()=>()=>{if(clip)URL.revokeObjectURL(clip.url)},[clip]);
    R.useEffect(()=>{
      if(typeof document==='undefined'||(!pending&&!notice))return;
      const panel=document.getElementById(notice?'re-success':'re-review');
      if(panel&&panel.getBoundingClientRect().top<0)panel.scrollIntoView({block:notice?'center':'start'});
    },[pending,notice]);
    if(!view?.enabled)return null;
    const live=view.progress, cfg=view.settings, busy=!!live||!!pending||view.stale;
    const fmt=n=>n.toLocaleString(lang,{maximumFractionDigits:2});
    const rows=view.items.filter(x=>x.state==='pending'), trash=view.items.filter(x=>x.state==='trash');
    const btn=(label,fn,style='secondary',disabled=false)=>h('button',{className:'btn btn-sm m-1 btn-'+style,disabled:busy||disabled,onClick:fn},label);
    const history=view.history||[];
    const events=history.filter(x=>x.state!=='trash').reverse();
    const volume=trash.reduce((sum,x)=>sum+x.old,0);
    const total=state=>history.filter(x=>x.state===state).reduce((n,x)=>n+x.old-x.size,0);
    const amount=n=>(Math.abs(n)>=1e9?fmt(n/1e9)+t(' GB',' Go'):bytes(n));
    const date=n=>new Date(n*1000).toLocaleString(lang);
    const clock=s=>s>=3600?Math.floor(s/3600)+' h '+Math.floor(s/60)%60+' min':
      s>=60?Math.floor(s/60)+' min '+Math.floor(s%60)+' s':Math.max(0,Math.floor(s))+' s';
    const stageNames={
      check:t('Checking files and tracks','Vérification des fichiers et des pistes'),
      backup:t('Moving original to trash','Mise en corbeille de l’original'),
      install:live?.restore?t('Restoring original','Restauration de l’original'):t('Installing HEVC copy','Transfert de la copie HEVC'),
      scan:t('Indexing in Stash','Réindexation dans Stash'),attach:t('Linking to the scene','Rattachement à la scène'),
      primary:t('Switching primary file','Changement du fichier principal'),verify:t('Verifying scene metadata','Contrôle des métadonnées'),
      return:t('Returning HEVC to review','Retour de la copie HEVC à valider'),finish:t('Final checks','Vérifications finales')
    };
    function tracking(){
      if(!live)return null;
      const percent=live.total?Math.min(99.9,Math.floor(1000*live.done/live.total)/10):null;
      const stale=view.now-live.at>60;
      return h('div',{className:'alert alert-info mt-3',id:'re-live',role:'status'},
        h('div',{className:'d-flex justify-content-between flex-wrap'},
          h('strong',null,'#'+live.scene+' · '+stageNames[live.phase]+(live.job?' · Stash #'+live.job:'')),
          h('span',null,t('Elapsed ','Écoulé ')+clock(view.now-live.start))),
        h('progress',{max:100,value:percent??undefined,style:{width:'100%',height:16},'aria-label':stageNames[live.phase]}),
        stale?h('span',null,t('Waiting for fresh progress. Do not retry.','En attente de nouvelles mesures. Ne pas relancer.')):
        percent!==null&&h('div',null,h('strong',null,fmt(percent)+' %'),' · '+amount(live.done)+' / '+amount(live.total),
          live.rate?' · '+bytes(live.rate)+'/s':'',
          live.eta!=null?t(' · Transfer remaining ≈ ',' · Transfert restant ≈ ')+clock(live.eta):''),
        h('small',null,t('Progress for this step. You can reopen this page.','Progression de cette étape. Vous pouvez rouvrir cette page.')));
    }
    function ledger(){
      if(!history.length)return null;
      return h('div',{id:'re-history',className:'mt-3 border-top pt-3'},
        h('div',{className:'row mx-0 mb-2'},[['trash',t('Savings pending purge','Gain en attente de purge')],['expired',t('Net gain after purge','Gain net après purge')]].map(([state,label])=>
          h('div',{key:state,className:'col-12 col-md-6 px-0'},h('small',null,label),h('h4',null,amount(total(state)))))),
        h('small',null,t('Original size minus HEVC size. Restored files are excluded from totals.',
          'Taille originale moins taille HEVC. Les restaurations sont exclues des totaux.')),
        events.length>0&&h('details',null,h('summary',null,t('Purged or restored','Purgés ou restaurés')+' · '+events.length),events.map((x,i)=>h('div',{key:i,className:'border-top py-2'},
          h('a',{href:'/scenes/'+x.scene,target:'_blank',rel:'noopener'},'#'+x.scene+' · '+x.title),
          h('div',null,x.at?date(x.at):t('Earlier replacement','Remplacement antérieur'),' · ',
            (x.state==='expired'?t('Purged','Purgé'):t('Restored','Restauré'))+(x.closed?' · '+date(x.closed):'')),
          h('div',null,amount(x.old)+' → '+amount(x.size)+' · ',
            h('b',null,x.state==='restored'?t('Gain cancelled','Gain annulé'):amount(x.old-x.size)+' ('+fmt(100*(1-x.size/x.old))+' %)'),
            ' · SSIM '+x.ssim)))));

    }
    const msg={
      empty:t('Permanently delete '+trash.length+' originals ('+amount(volume)+') now? HEVC copies stay active. This cannot be undone.',
        'Supprimer définitivement les '+trash.length+' originaux ('+amount(volume)+') maintenant ? Les copies HEVC restent actives. Cette action est irréversible.'),
      accept:t('Make HEVC the primary file and move the original to trash for '+cfg.days+' days?',
        'Utiliser la copie HEVC et placer l’original dans la corbeille pendant '+cfg.days+' jours ?'),
      reject:t('Permanently delete only the encoded copy?','Supprimer définitivement la copie réencodée uniquement ?'),
      restore:t('Restore the original and return HEVC to review?','Restaurer l’original et remettre la copie HEVC à valider ?'),
      settings:t('Apply these server settings to future batches?','Appliquer ces réglages du serveur aux prochains lots ?')
    };
    async function act(op,x={},options={}){
      if(pending)return;
      if(msg[op]&&!confirm((x.scene?'#'+x.scene+' · ':'')+msg[op]+(op==='settings'&&options.auto==='on'?
        t(' Automatic replacement will be enabled.',' Le remplacement automatique sera activé.') : '')))return;
      setNotice('');setError('');setPending(op);setClip(null);
      try{
        const {request}=await call(op,{id:x.id,...options});
        if(!request)throw Error('offline');
        for(let i=0;i<7200;i++){
          await new Promise(resolve=>setTimeout(resolve,1000));
          const result=await call('result',{request});
          if(result.wait){
            if(result.progress)setView(old=>({...old,progress:result.progress,now:result.now,stale:false}));
            continue;
          }
          if(result.error)throw Object.assign(Error(result.error),{detail:result.detail});
          if(result.clip){
            const blob=new Blob([Uint8Array.from(atob(result.clip),c=>c.charCodeAt(0))],{type:'video/mp4'});
            setClip({id:x.id,url:URL.createObjectURL(blob)});
          }else{
            setNotice({op,x,result});
            setEdit(null);
          }
          return;
        }
        throw Error('timeout');
      }catch(e){
        const errors={state:t('List changed. Review it again.','Liste modifiée. Vérifie-la à nouveau.'),busy:t('Stash is busy. Try again when the queue is empty.','File Stash occupée. Réessayer quand elle sera vide.'),
          tracks:t('Duration or track mismatch.','Durée ou pistes différentes.'),
          changed:t('Files changed. Check the scene.','Fichiers modifiés. Vérifier la scène.'),
          collision:t('File conflict.','Conflit de fichiers.')};
        const d=e.detail, side=d?.role==='source'?'Original':t('Copy','Copie');
        const tracks=a=>a.map(pair=>pair.join(' ')).join(', ')||'—';
        let description=errors[e.message]||t('Check the operation before retrying. ','Vérifier l’opération avant de réessayer. ')+e.message;
        if(d?.reason==='duration')description=t('Duration','Durée')+' '+d.original+' s → '+d.encoded+' s · Δ '+Math.abs(d.original-d.encoded).toFixed(3)+' s (≥ 0.500 s)';
        if(d?.reason==='dimensions')description=t('Resolution','Résolution')+' '+d.original.join('×')+' → '+d.encoded.join('×');
        if(d?.reason==='streams')description=t('Tracks','Pistes')+' · '+tracks(d.original)+' → '+tracks(d.encoded);
        if(d?.reason==='videoCount')description=side+' · '+d.count+t(' video streams detected, expected one',' pistes vidéo détectées, une attendue')+' ('+d.codecs.join(', ')+')';
        if(d?.reason==='cover')description=t('JPEG cover content differs.','Le contenu de la couverture JPEG diffère.');
        if(d?.reason==='codec')description=t('Expected HEVC, detected ','HEVC attendu, codec détecté ')+d.codec;
        setError((x.scene?'#'+x.scene+' · ':'')+description);
      }finally{setPending('');setView(await call('list').catch(()=>({...view,stale:true})))}
    }
    function card(x){
      const isTrash=x.state==='trash';
      return h('article',{key:x.id,className:'border-top py-3'},
        h('a',{href:'/scenes/'+x.scene,target:'_blank',rel:'noopener'},'#'+x.scene+' · '+x.title),
        h('div',null,amount(x.old)+' → '+amount(x.size)+' · '+amount(x.old-x.size)+' · '+fmt(x.gain)+' % · SSIM '+x.ssim),
        x.error&&h('div',{className:'text-warning'},t('Check required','Vérification requise')+' · '+x.error),
        isTrash?h('div',null,t('Original scheduled for deletion on ','Suppression de l’original prévue le ')+
          new Date(x.expires*1000).toLocaleString(lang),btn(t('Restore','Restaurer'),()=>act('restore',x),'primary')):
        h('div',null,
          btn(t('Compare','Comparer'),()=>act('preview',x,{offset:50}),'primary'),
          btn(t('Accept and replace','Accepter et remplacer'),()=>act('accept',x),'success'),
          btn(t('Reject copy','Refuser la copie'),()=>act('reject',x),'outline-danger')),
        clip?.id===x.id&&h('div',{className:'my-2'},
          h('div',{className:'d-flex justify-content-around'},h('b',null,'Original'),h('b',null,'HEVC')),
          h('video',{key:clip.url,src:clip.url,controls:true,autoPlay:true,muted:true,loop:true,playsInline:true,style:{width:'100%'}}),
          h('small',null,t('Silent 8 s previews · scaled for comparison','Aperçus muets de 8 s · résolution réduite')),
          [10,50,90].map(offset=>h(R.Fragment,{key:offset},btn(offset+' %',()=>act('preview',x,{offset})))),
          btn(t('Close','Fermer'),()=>setClip(null))));
    }
    const input=(key,label,min,max,step=1)=>h('label',{className:'mr-3'},label+' ',
      h('input',{id:'re-review-'+key,type:'number',min,max,step,value:edit[key],style:{width:'6em'},
        onChange:e=>setEdit({...edit,[key]:e.target.value})}));
    return h('section',{className:'card p-3 mb-3',id:'re-review',style:{overflowWrap:'anywhere'}},
      h('div',{className:'d-flex flex-wrap justify-content-between align-items-center'},
        h('h4',null,t('To review','À valider')+' · '+rows.length),
        btn(t('Replacement settings','Réglages du remplacement'),()=>setEdit(edit?null:{...cfg}))),
      h('div',null,t('Trash','Corbeille')+' · '+cfg.days+t(' days',' jours')+' · '+
        (cfg.auto?t('Auto replacement','Remplacement auto')+' ≥ '+cfg.gain+' % · SSIM ≥ '+cfg.target:
          t('Manual approval','Validation manuelle'))),
      edit&&h('div',{className:'p-2 my-2 border rounded'},
        input('days',t('Retention (days)','Rétention (jours)'),1,365),
        h('label',null,h('input',{id:'re-replace',type:'checkbox',checked:edit.auto,onChange:e=>setEdit({...edit,auto:e.target.checked})}),
          t(' Automatically replace future batches',' Remplacer automatiquement les prochains lots')),
        edit.auto&&h('div',null,input('gain',t('Minimum savings (%)','Gain minimal (%)'),0,99),
          input('target','SSIM ≥',0.9,1,0.001)),
        h('p',null,t('Server-wide. Current batches stay manual. Existing trash dates are unchanged.',
          'Réglage global. Les lots déjà lancés restent manuels. Les dates de suppression existantes ne changent pas.')),
        btn(t('Save settings','Enregistrer les réglages'),()=>act('settings',{},{
          days:+edit.days,auto:edit.auto?'on':'off',gain:+edit.gain,target:+edit.target
        }),'primary',!Number.isInteger(+edit.days)||+edit.days<1||+edit.days>365||edit.gain===''||+edit.gain<0||+edit.gain>99||+edit.target<0.9||+edit.target>1)),
      view.stale&&h('p',{role:'alert'},t('Review service offline','Service de validation indisponible')),
      tracking(),
      pending&&!live&&h('p',{role:'status'},pending==='preview'?t('Preparing comparison…','Préparation de la comparaison…'):t('Processing…','Traitement en cours…')),
      notice&&h('div',{role:'status',id:'re-success',className:notice.result.kept?.length?'alert alert-warning mt-3':'alert alert-success mt-3'},
        h('strong',null,(notice.x.scene?'#'+notice.x.scene+' · ':'')+({
          accept:t('Replacement complete. HEVC is active.','Remplacement terminé. La copie HEVC est active.'),
          restore:t('Original restored.','Original restauré.'),
          reject:t('Copy deleted. Original kept.','Copie supprimée. Original conservé.'),
          empty:t('Originals deleted','Originaux supprimés')+' · '+notice.result.purged+
            (notice.result.kept?.length?t(' · Kept for verification #',' · Conservés pour vérification #')+notice.result.kept.join(', #'):''),
          settings:t('Settings saved.','Réglages enregistrés.')
        })[notice.op]),
        notice.op==='accept'&&trash.some(x=>x.id===notice.x.id)&&h('div',null,
          t('Savings after purge ','Gain après purge ')+amount(notice.x.old-notice.x.size)+' · ',
          btn(t('Restore original','Restaurer l’original'),()=>act('restore',notice.x),'success')),
        btn(t('Dismiss','Fermer'),()=>setNotice(''),'outline-secondary')),
      error&&h('p',{role:'alert',className:'alert alert-danger'},error),
      view.items.filter(x=>x.state==='recover').map(x=>h('p',{key:x.id,role:'alert'},'#'+x.scene+t(' · Interrupted. Inspect files before recovery.',' · Opération interrompue. Vérifier les fichiers avant récupération.'))),
      rows.map(card),
      h('details',null,h('summary',null,t('Trash','Corbeille')+' · '+trash.length+' · '+amount(volume)),
        trash.length>0&&view.trashToken&&btn(t('Empty trash','Vider la corbeille'),
          ()=>act('empty',{},{snapshot:view.trashToken,confirm:'EMPTY'}),'outline-danger'),
        trash.map(card)),ledger());
  }
  function Page() {
    const [lang,L]=state(localStorage.reLang||'en'), [rows,A]=state([]), [ids,S]=state([]),
      [filter,F]=state('main'), [search,Q]=state(''), [busy,B]=state(false), [progress,P]=state(''),
      [auto,setAuto]=state(localStorage.reStrategy==='auto'),
      [minimum,setMinimum]=state(localStorage.reMinimum||''),
      [target,setTarget]=state(localStorage.reSSIM||'0.990'),
      [crf,C]=state(23), [limit,N]=state(50), [job,J]=state(JSON.parse(localStorage.reJob||'null')),
      [report,T]=state(null), [err,E]=state('');
    const t=(en,fr)=>lang==='fr'?fr:en;
    const bytes=n=> (n/1e6).toLocaleString(lang,{maximumFractionDigits:2})+t(' MB',' Mo');
    const button=(label,fn,disabled=false,style='secondary')=>h('button',{className:'btn btn-'+style+' m-1',disabled,onClick:fn},label);
    const visible=rows.filter(r=>(filter==='hog'?r.hog:filter==='tag'?r.scene.tags.some(x=>x.name==='Re-encode'):!r.efficient)
      && (r.scene.id+' '+r.scene.title+' '+r.f.basename).toLowerCase().includes(search.toLowerCase()));
    const selected=rows.filter(r=>ids.includes(r.scene.id));
    const sum=k=>selected.reduce((n,r)=>n+r[k],0);
    async function scan(){
      B(true); E(''); S([]); A([]);
      try {
        const all=[];
        for(let page=1;;page++){
          const {findScenes:x}=await query('query($page:Int!){findScenes(filter:{page:$page,per_page:500,sort:"id",direction:ASC}){count scenes{id title tags{name} files{id basename size duration width height video_codec bit_rate}}}}',{page});
          all.push(...x.scenes); P(all.length+' / '+x.count);
          if(all.length>=x.count || !x.scenes.length)break;
        }
        A(estimate(all));
      } catch(e){E(e.message)} finally{B(false)}
    }
    function difference(delta){
      if(delta===0)return t(' · Same size',' · Taille identique');
      return (delta>0?t(' · Smaller by ',' · Gain de '):t(' · Larger by ',' · Surcoût de '))+bytes(Math.abs(delta));
    }
    R.useEffect(()=>{
      if(!job)return;
      let stopped=false, timer, inactive=0;
      async function poll(){
        try{
          const data=await query('mutation($a:Map!){runPluginOperation(plugin_id:"reencode",args:$a)}',{a:{action:'status',token:job.token}});
          const x=data.runPluginOperation;
          if(stopped)return;
          if(x.state!=='done'){
            const {findJob:j}=await query('query($id:ID!){findJob(input:{id:$id}){status}}',{id:String(job.id)});
            if(stopped)return;
            inactive=!j||['FINISHED','CANCELLED','FAILED'].includes(j.status)?inactive+1:0;
            // Re-read the report once in case it was finalized between requests.
            if(inactive>=2)x.state='interrupted';
            else timer=setTimeout(poll,5000);
          }
          T(x);
        }catch(e){if(!stopped)E(e.message)}
      }
      poll();
      return ()=>{stopped=true;clearTimeout(timer)};
    },[job]);
    async function submit(mode){
      const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
      const selection=selected.map(r=>[r.scene.id,r.f.id,r.size]);
      if(mode==='full'&&!confirm(t('Create full copies? ','Créer les copies intégrales ? ')+selection.length+' × HEVC CRF '+(auto?'Auto · SSIM ≥ '+target:crf)+(minimum!==''?' · ≥ '+minimum+'%':'')))return;
      B(true); E('');
      try{
        await query('mutation($a:Map!){runPluginOperation(plugin_id:"reencode",args:$a)}',{a:{action:'status',token}});
        const data=await query('mutation($a:Map!){runPluginTask(plugin_id:"reencode",task_name:"Encode selection",args_map:$a)}',
          {a:{action:'encode',mode,token,crf,strategy:auto?'auto':'manual',target,minimum,selection:JSON.stringify(selection)}});
        const next={token,selection,id:data.runPluginTask};
        localStorage.reJob=JSON.stringify(next); T(null); J(next);
      }catch(e){E(e.message)}finally{B(false)}
    }
    const invalid=(minimum!==''&&!/^[0-9]{1,2}$/.test(minimum)) || (auto&&!(+target>=0.9&&+target<=1));
    const locked=invalid||busy||!ids.length||!!(job&&!['done','interrupted'].includes(report?.state));
    return h('main',{className:'container py-4', 'data-theme-source':typeof document!=='undefined'&&document.documentElement.hasAttribute('data-ember-locale')?'ember':'stash'},
      h('div',{className:'float-right'},button(lang==='fr'?'English':'Français',()=>L(localStorage.reLang=t('fr','en')))),
      h('h2',null,'Reencode'),
      h(Review,{t,lang,bytes}),
      h(Containers,{t,lang}),
      h('p',null,t('First file per scene · Insights estimates · * half the median rate (fewer than five HEVC/AV1 references).','Premier fichier par scène · Estimations Insights · * moitié du débit médian (moins de cinq références HEVC/AV1).')),
      button(t('Analyze library','Analyser la bibliothèque'),scan,busy,'primary'),' ',progress,
      err&&h('p',{role:'alert'},err),
      h('div',{className:'card p-3 my-3'},
        h('h5',null,ids.length+'/20 · '+bytes(sum('size'))+t(' → estimated ',' → estimation ')+bytes(sum('size')-sum('gain'))+t(' · potential savings ',' · gain potentiel ')+bytes(sum('gain'))),
        h('p',null,t('Copies use extra space until approved replacements expire from trash. Samples contain video only.','Les copies prennent de la place jusqu’à la purge des originaux remplacés. Extraits sans audio.')),
        h('div',{className:'d-flex flex-wrap align-items-center'},
          h('label',{className:'mr-4'},t('Minimum savings (%) ','Économie minimale (%) '),
            h('input',{id:'re-min',type:'number',min:0,max:99,step:1,style:{width:'7em'},placeholder:t('Off','Désactivé'),value:minimum,
              onChange:e=>setMinimum(localStorage.reMinimum=e.target.value)})),
          h('label',{className:'mr-4'},h('input',{id:'re-auto',type:'checkbox',checked:auto,onChange:e=>{
            localStorage.reStrategy=e.target.checked?'auto':'manual';setAuto(e.target.checked);
          }}),t(' Auto CRF',' CRF automatique')),
          auto?h('label',null,'SSIM ≥ ',h('input',{id:'re-target',type:'number',min:0.9,max:1,step:0.001,value:target,
            onChange:e=>setTarget(localStorage.reSSIM=e.target.value)})):
            h('label',null,'HEVC · CRF '+crf+' ',h('input',{type:'range',min:18,max:30,value:crf,onChange:e=>C(+e.target.value)}))),
        h('small',null,t('Minimum applies to actual full copies only. Blank disables it.','Seuil sur la taille réelle des copies intégrales uniquement. Laisser vide pour désactiver.')),
        auto&&h('small',null,t('Up to 7 sample encodes per file. Full copies must also meet the SSIM target.','Jusqu’à 7 essais par fichier. La copie complète doit aussi atteindre le SSIM demandé.')),
        invalid&&h('span',{role:'alert'},t('Enter 0–99% (integer) and SSIM 0.9–1.','Saisir un entier de 0 à 99 % et un SSIM de 0,9 à 1.')),
        h('div',null,
          button(t('Compare 10 s','Comparer 10 s'),()=>submit('sample'),locked,'primary'),
          button(t('Create MKV copies','Créer les copies MKV'),()=>submit('full'),locked))),
      job&&h('section',{className:'card p-3 mb-3'},
        h('strong',null,'#'+job.id+' · '+(report?.folder||job.token)+' · '+(report?.state==='interrupted'?t('Incomplete report · check queue','Rapport incomplet · vérifier la file'):report?.state==='done'?t('Finished','Terminé'):t('Check Stash queue','Voir la file Stash'))),
        h('div',null,button(t('Dismiss report (does not cancel)','Masquer le rapport (sans annuler)'),()=>{delete localStorage.reJob;J(null);T(null)})),
        report?.strategy&&h('small',null,report.strategy==='auto'?'Auto · SSIM ≥ '+report.target:'CRF '+report.crf,
          report.mode==='full'&&report.minimum!=null?t(' · Minimum savings ',' · Économie minimale ')+report.minimum+'%':''),
        report?.results?.map((x,i)=>h('details',{key:i},
          h('summary',null,x.error?'#'+x.scene+' · '+(x.error==='space'?t('Insufficient temporary space','Espace temporaire insuffisant')+
            (x.free!=null?' · '+bytes(x.free)+t(' free · 2 GiB reserve',' libres · réserve de 2 Gio'):''):
            x.error==='missing'?t('Source missing from Stash path','Source absente du chemin indiqué par Stash'):x.error==='source'?t('Source changed. Analyze again.','Source modifiée. Relancer l’analyse.'):t('Failed','Échec')+' '+x.error):
            x.skipped?'#'+x.scene+t(' · Not kept · ',' · Non conservé · ')+
              (x.skipped==='saving'?t('Savings below minimum','Gain sous le seuil'):
                x.skipped==='sample'?t('No qualifying sample','Aucun extrait conforme'):t('Full SSIM below target','SSIM final insuffisant'))+
              ' · CRF '+x.crf+' · SSIM '+x.ssim+(x.saving!=null?' · '+x.saving+'%':''):
            x.file+' · '+bytes(x.size)+' · SSIM '+x.ssim+(report.mode==='full'?difference(job.selection[i][2]-x.size)+(x.saving!=null?' ('+x.saving+'%)':''):'')),
          x.trials?.length>0&&h('p',null,t('Sample results','Essais sur extrait')+' · '+x.trials.map(a=>'CRF '+a.crf+' → '+a.ssim).join(' / ')),
          !x.error&&!x.skipped&&h('div',{className:'d-flex'},['before','after'].map((k,j)=>h('figure',{key:k,style:{width:'50%'}},
            h('figcaption',null,j?'HEVC':'Original'),h('img',{width:'100%',alt:k,src:'data:image/jpeg;base64,'+x[k]}))))))),
      h('select',{value:filter,onChange:e=>{F(e.target.value);S([]);N(50)}},
        h('option',{value:'main'},t('Outside HEVC / AV1','Hors HEVC / AV1')),
        h('option',{value:'hog'},t('Space hogs · all codecs','Gros consommateurs · tous codecs')),
        h('option',{value:'tag'},'Tag · Re-encode')),
      h('input',{className:'m-2',placeholder:t('Title, file or ID','Titre, fichier ou ID'),value:search,onChange:e=>{Q(e.target.value);S([]);N(50)}}),
      visible.length,button(t('Top 20','Les 20 premiers'),()=>S(visible.slice(0,20).map(r=>r.scene.id))),button(t('Clear','Désélectionner'),()=>S([])),
      h('div',{className:'table-responsive'},h('table',{className:'table table-hover'},
        h('thead',null,h('tr',null,['',t('Scene','Scène'),t('Video','Vidéo'),t('Size','Taille'),t('Potential savings','Gain potentiel')].map(k=>h('th',{key:k},k)))),
        h('tbody',null,visible.slice(0,limit).map(({scene:s,f,size,gain,group})=>{
          const checked=ids.includes(s.id);
          return h('tr',{key:s.id},
            h('td',null,h('input',{type:'checkbox','aria-label':'#'+s.id,checked,disabled:!checked&&ids.length>=20,onChange:()=>S(checked?ids.filter(x=>x!==s.id):ids.concat(s.id))})),
            h('td',null,h('a',{href:'/scenes/'+s.id,target:'_blank',rel:'noopener'},s.title||f.basename),h('small',{className:'d-block'},'#'+s.id+' · '+f.basename)),
            h('td',null,f.video_codec+' '+f.width+'×'+f.height),h('td',null,bytes(size)),h('td',null,bytes(gain)+(group.fast.length<5?' *':'')));
        })))),
      visible.length>limit&&button(t('More','Suite'),()=>N(limit+50)));
  }
  api.register.route(route,Page);
  api.patch.before('MainNavBar.MenuItems',props=>{
    if(R.Children.toArray(props.children).some(x=>x?.props?.eventKey===route))return [props];
    const icon=h('svg',{className:'svg-inline--fa nav-menu-icon d-block d-xl-inline mb-2 mb-xl-0',width:'1em',height:'1em',viewBox:'0 0 24 24',stroke:'currentColor',fill:'none',strokeWidth:2},
      h('path',{d:'M3 9a9 9 0 0 1 16-3l2 3m0-6v6h-6M21 15a9 9 0 0 1-16 3l-2-3m0 6v-6h6M10 9l5 3-5 3Z'}));
    const tile=h(Bootstrap.Nav.Link,{key:route,as:'div',eventKey:route,className:'col-4 col-sm-3 col-md-2 col-lg-auto'},
      h(ReactRouterDOM.NavLink,{to:route,exact:true,activeClassName:'active',className:'btn minimal p-4 p-xl-2 d-flex d-xl-inline-block flex-column justify-content-between align-items-center'},icon,h('span',null,'Reencode')));
    return [{...props,children:h(R.Fragment,null,props.children,tile)}];
  });
})();

})();
