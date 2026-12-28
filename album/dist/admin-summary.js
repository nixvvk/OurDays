'use strict';
// Decide the next useful step from the server's actual state. The People
// queue is optional. A large recognition backlog never blocks the album.
function carePlan(library, inbox, groups, copy, checked=false){
 const empty=library?.totalPhotos===0;
 const privacy=inbox?.review, waiting=inbox?.held;
 const uploads=waiting ? waiting.copy+waiting.frame+waiting.unsure+(waiting.video||0) : null;
 const review={key:'review',title:'Check photo privacy',description:'Decide whether flagged photos should be visible in the album.',amount:privacy,action:'Check photos'};
 const heldTask={key:'held',title:'Sort imports',description:'Check names, dates, documents, screenshots, private photos and videos.',amount:uploads,action:'Review uploads'};
 const add={key:'upload',title:'Add your first photos',description:'Start with a few photos from one day or trip.',action:'Add photos'};
 const setup={key:'members',title:'Check your family list',description:'Add the people you want to find in photos. Then try a small upload.',action:'Check names'};
 const grouping={key:'series',label:'Start',title:'Group similar photos',description:'Stack repeated shots together. You can always open a stack to see every photo.',action:'See how it works'};
 const questions={key:'series',title:'Review similar photos',description:'Review uncertain groups and choose the photo shown for each stack.',action:'Review groups',amount:groups?.open};
 const busy={key:'series',title:'Grouping photos',description:'You can leave this page while the album compares your photos.',action:'View progress',label:'In progress'};
 const people={key:'people',title:'Quick setup',description:'Start with names from your library. Review a person in up to five short rounds.',action:'View suggestions',label:inbox?.peopleReady?'Setup complete':'Optional'};
 if(inbox?.peopleChecks)Object.assign(people,{title:'Face checks',description:'Check ten faces at a time. Only you can add a name.',action:'Start checking',amount:inbox.peopleChecks,label:''});
 const covers={key:'covers',title:'Choose event covers',description:'Compare a few possible covers per event. Your picks improve the next suggestions.',label:'5 at a time'};
 const discover={key:'discover',title:'People',description:'Browse suggestions, unnamed faces and groups saved for later.',label:globalThis.VideoPeople?.waits(inbox)||'Optional'};
 const backupTask={key:'backup',title:'Back up the album',description:'Keep a second copy of the album on a separate drive.',action:'Check backup'};
 if(!copy)backupTask.label='Not available';
 else if(copy.stalled){backupTask.label='Backup stalled';backupTask.description=stalledBackup(copy)}
 else if(copy.running)backupTask.label='In progress';
 else if(!copy.folder)backupTask.label='Set up';
 else if(copy.last && !copy.last.ok){backupTask.label='Backup failed';backupTask.description=backupFailure(copy.last)}
 else if(drillFailed(copy)){backupTask.label='Restore check failed';backupTask.description=drillSummary(copy)}
 else if(copy.drill?.current&&copy.drill.state==='incomplete'){backupTask.label='Restore check incomplete';backupTask.description=drillSummary(copy)}
 else if(copy.last?.videosMissing?.count){backupTask.label='Videos missing';backupTask.description=missingVideos(copy.last)}
 else if(copy.sameDisk==null&&!copy.container)backupTask.label='Status unavailable';
 else if(copy.sameDisk)backupTask.label='Same drive';
 else if(copy.last?.heldRemovals)backupTask.label='Check files';
 else if(!copy.last)backupTask.label='Waiting';
 else backupTask.label='Last copy saved';
 backupTask.done=!!copy?.folder&&!!copy.last?.ok&&(copy.sameDisk===false||(copy.sameDisk==null&&!!copy.container))&&!copy.running&&!copy.last.heldRemovals&&!copy.last.videosMissing?.count&&!drillFailed(copy)&&!(copy.drill?.current&&copy.drill.state==='incomplete');
 const stack=groups?.progress?.busy?busy:groups?.compact?questions:grouping;
 if(groups?.compact){
  const n=groups.compact.rounds||0;
  const due=groups.compact.newAnswers>=10;
  questions.amount=n>=3?0:Math.min(groups.open,Math.max(0,10-(groups.compact.newAnswers||0)));
  if(due&&n<3)questions.label='Check again';
  if(n>=3)questions.label='Setup complete';
  questions.description=due?'Round complete. Run grouping again to apply your answers.':'Check uncertain groups in three short rounds. Your choices guide the next pass.';
 }
 if(!groups?.available)stack.label='Not available';
 const rows=[];
 if(empty){if(checked){setup.done=true;setup.label='Checked'}rows.push(setup,add)}
 if(!empty && inbox?.people!=null)rows.push(people);
 if(uploads||!empty||!inbox)rows.push(heldTask);
 if(privacy||!inbox)rows.push(review);
 const trips={key:'homes',title:'Photos to decide',description:'Choose where uncertain trip photos belong.',action:'Review trip photos',amount:inbox?.tripQuestions};
 if(inbox?.tripQuestions)rows.push(trips);
 if(!empty && groups?.available!==false)rows.push(stack);
 if(!empty)rows.push(covers);
 if(!empty&&inbox?.people!=null)rows.push(discover);
 rows.push(backupTask);
 const viewAlbum={key:'album',title:'Enjoy your album',description:'There are no waiting uploads or privacy checks. You can come back to organizing whenever you like.',action:'Open album'};
 const missing={key:'refresh',title:'Some counts are missing',description:'Check the connection to your album and try again.',action:'Try again'};
 let next=viewAlbum;
 if(library&&!empty&&inbox?.people>0&&inbox.peopleReady===false)next=people;
 else if(uploads>0)next=heldTask;
 else if(privacy>0)next=review;
 else if(inbox?.tripQuestions>0)next=trips;
 else if(!inbox||!library||inbox.tripQuestionsUnavailable)next=missing;
 else if(empty)next=checked?add:setup;
 else if(inbox.people>0&&inbox.peopleReady!==true)next=people;
 else if(groups?.available && (stack!==questions||questions.amount>0||questions.label==='Check again'))next=stack;
 else if(!groups||!copy)next=missing;
 else if(copy.stalled||(!backupTask.done&&!copy.running))next=backupTask;
 return {next,rows,empty};
}
function careLink(key){
 if(key==='album')return $('.brand').getAttribute('href');
 if(key==='upload')return $('.care-add').getAttribute('href');
 if(key==='refresh')return '#admin-overview';
 return tools.get(key).getAttribute('href');
}
let countRequest=0;
function resetPhotoCounts(){
 countRequest++;
 $('#photo-counts').open=false;
 $('#photo-count-status').textContent='';
 $('#photo-count-list').hidden=true;
 $('#photo-count-list').textContent='';
}
function countBreakdown(c){
 return [
  ['Published uploads',c.published],
  ['Permanently removed',-c.purged],
  ['Hidden from the album',-c.hidden],
  ['Only in removed events',-c.removed],
  ['No event found',-c.unlinked],
  ['Other visible photos',c.other],
  ['Distinct visible photos',c.distinct],
  ['Extra appearances in events',c.repeated],
  ['Album total',c.totalPhotos]
 ];
}
$('#photo-counts').addEventListener('toggle',async()=>{
 const panel=$('#photo-counts'),list=$('#photo-count-list'),status=$('#photo-count-status');
 if(!panel.open)return resetPhotoCounts();
 const request=++countRequest;
 status.textContent='Checking photo counts…';
 try{
  const c=await api('/api/admin/photo-counts');
  if(request!==countRequest||!panel.open)return;
  list.replaceChildren();
  for(const [label,value] of countBreakdown(c)){
   const key=document.createElement('dt'),amount=document.createElement('dd');
   key.textContent=label;amount.textContent=(value||0).toLocaleString(Locale.locale);
   list.append(key,amount);
  }
  list.hidden=false;
  status.textContent=[c.unlinked?'Some published uploads have no event. Check the album before making changes.':'',AdminCounts.videos(summaryLibrary)?'Videos count as photos in this list.':''].filter(Boolean).join(' ');
 }catch(e){
  if(request===countRequest&&panel.open)status.textContent='Could not check the counts. Close and reopen to retry.';
 }
});
let summaryLibrary=null,summaryPrivacy=null,summaryData=null;
function showAlbumTotals(library){
 summaryLibrary=library;
 if(summaryData)drawTrainingSummary(summaryData);
 // Refreshes while work is running must not close a breakdown being read.
 if($('#photo-counts').open&&$('#photo-counts').dataset?.total!==String(library?.totalPhotos))resetPhotoCounts();
 if($('#photo-counts').dataset)$('#photo-counts').dataset.total=String(library?.totalPhotos);
 const n=value=>value.toLocaleString(Locale.locale);
 $('#care-totals').textContent=library ? AdminCounts.total(library)+' · '+eventWord(library.totalEvents).replace(String(library.totalEvents),n(library.totalEvents)) : 'Album totals unavailable';
}
function drawOverview(library,inbox,groups,copy){
 summaryPrivacy=inbox?.review??null;
 if(!indexReadyForReview && inbox)inbox={...inbox,people:null,peopleChecks:0};
 const {next,rows,empty}=carePlan(library,inbox,groups,copy,familyChecked||!!window.AlbumSettings?.members?.length);
 if(typeof ShortHome!=='undefined')ShortHome.offer(inbox);
 const n=value=>value.toLocaleString(Locale.locale);
 showAlbumTotals(library);
 $('#care-kicker').textContent=next.key==='album'?'All caught up':empty?'Getting started':'Next step';
 $('#care-action').textContent=next.title;
 $('#care-explain').textContent=next.key==='held'?'These photos and videos are still private. Add the ones you want everyone to see, or set them aside.':next.key==='review'?'Some photos may be private. Check which ones your family can see.':next.description;
 if(next.amount>0)$('#care-kicker').textContent+=' · '+n(next.amount);
 if(next.label==='Optional')$('#care-kicker').textContent=next.label;
 const go=$('#care-go');go.href=careLink(next.key);go.querySelector('span').textContent=next.action;
 go.onclick=next.key==='refresh'?ev=>{ev.preventDefault();openTool(true)}:null;
 tools.get('people').hidden=!indexReadyForReview;
 const list=$('#care-tasks');
 list.replaceChildren();
 for(const task of rows){
  if(task===next)continue;
  if(empty&&task.key==='backup'&&window.AdminOverview)continue;
  const row=document.createElement('a');
  row.className='care-task';
  row.href=careLink(task.key);
  const sec=tools.get(task.key);
  const icon=task.key==='upload'?$('#care-upload-icon').content.firstElementChild:(sec?.querySelector('svg')||$(`#care-tools a[data-area="${sec?.closest?.('[data-topics]')?.dataset.topics}"] svg`));
  const done=task.done||(task.amount===0&&task.label!=='Check again');
  let label=task.label;
  if(task.amount>0)label=task.key==='series'?'Groups · '+n(task.amount):task.key==='held'?'Waiting · '+n(task.amount):photoWord(task.amount).replace(String(task.amount),n(task.amount));
  else if(done&&!label)label=task.key==='series'?'No groups waiting':'Up to date';
  else if('amount' in task&&task.amount==null)label='Not available';
  const urgent=task.amount>0||task===next||task.key==='backup'&&(copy?.stalled||copy?.last?.ok===false);
  row.classList.toggle('done',!!done);
  row.classList.toggle('attention',!!urgent);
  row.innerHTML='<span class="care-symbol"></span><span class="care-description"><strong></strong><small></small></span><span class="care-count"></span><span class="care-chevron" aria-hidden="true"></span>';
  if(icon)row.firstElementChild.append(icon.cloneNode(true));
  row.querySelector('strong').textContent=task.title;
  row.querySelector('small').textContent=task.description;
  row.querySelector('.care-count').textContent=label||'Open';
  list.append(row);
 }
}
const READY_ORDER=['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy'];
const READY_KNOWN=new Set([...READY_ORDER,'callers','archive','faces','videos']);
const CONTAINER_DISK='In Docker the album cannot see which disk this folder is on. Make sure that it is not the disk of the album.';
const READY_STATES=new Set(['done','needs','off','unknown']);
function normalizeReady(payload){
 if(!payload||typeof payload!=='object'||!Array.isArray(payload.points))return null;
 const byId=new Map();
 for(const raw of payload.points){
  if(!raw||typeof raw!=='object'||typeof raw.id!=='string'||!READY_KNOWN.has(raw.id))continue;
  const state=typeof raw.state==='string'&&READY_STATES.has(raw.state)?raw.state:'unknown';
  const item={id:raw.id,state};
  if((raw.id==='waiting'||raw.id==='originals'||raw.id==='archive')&&Number.isInteger(raw.count)&&raw.count>=0)item.count=raw.count;
  if(raw.id==='archive'&&raw.waiting===true)item.waiting=true;
  if(raw.id==='space')Object.assign(item,window.AdminSpace?.facts(raw));
  if(raw.id==='backupDisk'&&raw.container===true)item.container=true;
  if(raw.id==='backupDisk'&&Number.isInteger(raw.missingVideos)&&Number.isFinite(raw.missingSpace))Object.assign(item,{missingVideos:raw.missingVideos,missingSpace:raw.missingSpace});
  if(raw.id==='secure'&&state==='needs'&&typeof raw.expires==='string'&&Number.isFinite(Date.parse(raw.expires)))item.expires=raw.expires;
  if(raw.id==='videos')Object.assign(item,VideoReady.facts(raw));
  if(raw.id==='restoreCheck'&&typeof raw.at==='string'&&raw.at.trim())item.at=raw.at.trim();
  byId.set(raw.id,item);
 }
 const list=READY_ORDER.map(id=>byId.get(id)||{id,state:'unknown'});
 // Sent only by an album in Docker behind a published port.
 if(byId.has('callers'))list.splice(READY_ORDER.indexOf('secure')+1,0,byId.get('callers'));
 // Sent only when pictures of the first archive could not be read.
 if(byId.has('archive'))list.splice(list.findIndex(p=>p.id==='originals')+1,0,byId.get('archive'));
 for(const id of ['faces','videos'])if(byId.has(id))list.push(byId.get(id));
 return list;
}
function readyInfo(point){
 const n=value=>value.toLocaleString(Locale.locale);
 const fmtDate=iso=>{const ms=Date.parse(iso);return Number.isNaN(ms)?iso:new Date(ms).toLocaleString(Locale.locale,{dateStyle:'medium',timeStyle:'short'})};
 const entries={
  signIn:{title:'Administrator sign-in',href:'#admin-accounts',action:'Open Administrators',done:'Protected by an administrator password.',needs:'Set up an administrator password.',off:'Off',unknown:'Could not check right now.'},
  secure:{title:'Secure connection',href:'/https-guide.txt',external:true,action:'Open HTTPS guide',done:'Encrypted HTTPS is in use.',needs:point.expires?`Renew the HTTPS certificate by ${fmtDate(point.expires)}. Restart the album after renewal.`:'Open the album over HTTPS to keep passwords private.',off:'Not using HTTPS on this connection.',unknown:'Could not check right now.'},
  callers:{title:'Only callers from home',done:'Could not check right now.',needs:'Could not check right now.',off:'Off',unknown:'In Docker the album cannot be sure that a caller is at home. Never forward its port on the router.'},
  space:{title:'Free disk space',href:'#admin-backup',action:'Open Backup',done:'Enough free space for photos and backups.',needs:'Disk space is running low.',off:'Off',unknown:'Could not check right now.',...(point.id==='space'&&window.AdminSpace?.words(point))},
  backupDisk:{title:'Backup on another disk',href:'#admin-backup',action:'Open Backup',offHref:'#admin-backup',offAction:'Open Backup',done:'Backups are stored on a separate disk.',needs:point.missingVideos?`Videos that do not fit on the backup disk: ${n(point.missingVideos)}. Space missing: ${size(point.missingSpace)}. Choose a larger disk.`:'Choose a backup folder on another disk.',off:'Backups are switched off.',unknown:point.container?CONTAINER_DISK:'Could not check right now.'},
  restoreCheck:{title:'Last restore check',href:'#admin-backup',action:'Open Backup',done:point.at?`Last checked: ${fmtDate(point.at)}`:'The latest backup passed its restore check.',needs:point.at?`Check needed. Last checked: ${fmtDate(point.at)}`:'Run a restore check on the latest backup.',off:'No backup to check yet.',unknown:'Could not check right now.'},
  waiting:{title:'Files still waiting',href:'#admin-held',action:'Open Sort imports',done:'No uploaded files are waiting to finish.',needs:typeof point.count==='number'?`Files not safely in the album yet: ${n(point.count)}`:'Some uploaded files have not finished yet.',off:'Off',unknown:'Could not check right now.'},
  originals:{title:'Missing originals',href:'#admin-backup',action:'Open Backup',done:'Every published upload has its original stored.',needs:typeof point.count==='number'?`Published uploads missing an original: ${n(point.count)}`:'Some published uploads are missing their original file.',off:'Off',unknown:'Could not check right now.'},
  archive:{title:'Unreadable archive pictures',href:'#admin-backup',action:'Open Backup',done:'Every archive picture can be compared with new uploads.',needs:point.waiting?`New uploads are waiting. Archive pictures that cannot be read: ${n(point.count||0)}. The picture folder may be missing: connect its disk or restore the folder. The album looks again every minute.`:typeof point.count==='number'?`Pictures skipped: ${n(point.count)}. New copies of them cannot be recognised. Restore the picture files from a backup, then restart the album.`:'Some archive pictures could not be read, so new copies of them cannot be recognised.',off:'Off',unknown:'Could not check right now.'},
  documents:{title:'Document and screenshot check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for documents and screenshots.',needs:'Unavailable. Check that Tesseract with English data runs on this computer, then restart the album.',off:'Missing. Install Tesseract with English data and restart the album.',unknown:'Not verified yet. Check uploads for private papers yourself until verified.'},
  privacy:{title:'Private content check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for private content.',needs:'Unavailable. Run setup_readers.py to repair the private content reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Run setup_readers.py or check uploads yourself until verified.'},
  faces:{title:'Face recognition',href:'#admin-training',action:'Open Training',done:'Active. Reads faces locally and suggests family members.',needs:'Unavailable. Run setup_readers.py to repair the face reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Check the face reader setup and restart the album.'}
 };
 return point.id==='videos'?VideoReady.words(point):entries[point.id];
}
function drawReady(payload){
 const section=$('#care-ready'),list=$('#care-ready-list');
 if(!section||!list)return;
 const points=normalizeReady(payload);
 list.replaceChildren();
 if(!points){section.hidden=true;return}
 const badges={done:'Done',needs:'Needs you',off:'Off',unknown:'Unknown'};
 for(const point of points){
  const info=readyInfo(point);
  const li=document.createElement('li');
  li.className='ready-item ready-'+point.state;
  li.dataset.readyId=point.id;
  li.dataset.readyState=point.state;
  const text=document.createElement('div');
  text.className='ready-text';
  const title=document.createElement('strong');
  title.textContent=info.title;
  const detail=document.createElement('small');
  detail.textContent=info[point.state];
  text.append(title,detail);
  const meta=document.createElement('div');
  meta.className='ready-meta';
  const badge=document.createElement('span');
  badge.className='ready-badge';
  badge.textContent=badges[point.state];
  meta.append(badge);
  const off=point.state==='off'&&info.offHref;
  if(off||point.state==='needs'&&info.href){
   const link=document.createElement('a');
   link.className='ready-link';
   link.href=off||info.href;
   link.textContent=off?info.offAction:info.action;
   if((off&&!off.startsWith('#'))||info.external){link.target='_blank';link.rel='noopener noreferrer'}
   meta.append(link);
  }
  li.append(text,meta);
  list.append(li);
 }
 section.hidden=false;
}
let overviewScanTimer,overviewScanRequest=0;
async function overviewScans(version){
 const box=$('#care-scans');
 if(!box)return;
 clearTimeout(overviewScanTimer);
 const request=++overviewScanRequest;
 const states=await Promise.all(['people','pets'].map(async kind=>{
  try{return (await api(resultPath+'?kind='+kind,undefined,tabSignal())).scan}catch{return null}
 }));
 if(version!==navigation||activeTool!=='people'||request!==overviewScanRequest)return;
 box.innerHTML=states.map((s,i)=>s&&['running','queued','paused','failed'].includes(s.state)?
  `<a href="${i?'#admin-pets':'?people=results'}">${i?'Pets':'People'} · ${scanSummary(s)}</a>`:'').join('');
 box.hidden=!box.innerHTML;
 if(states.some(s=>['queued','running'].includes(s?.state)))overviewScanTimer=setTimeout(()=>overviewScans(version),5000);
}
async function overview(version){
 OwnAdds.news(version);TellUs.load(version);window.AdminGrownUp?.load?.(version);
 const signal=tabSignal();
 if(window.AdminOverview)return AdminOverview.load(version,{
  signal,current:()=>version===navigation,
  drawEmpty:(l,i,g,c)=>drawOverview(l,i,g,c),
  onLibrary:l=>showAlbumTotals(l),
  onInbox:i=>{summaryPrivacy=i?.review??null;if(typeof ShortHome!=='undefined'&&i)ShortHome.offer(i)},
  onDone:(l,i,g,c)=>{if(c?.running)refreshTimer=setTimeout(()=>overview(version),5000)}
 });
 const optional=async path=>{try{return await api(path,undefined,signal)}catch{return null}};
 const [album,inbox,groups,copy,ready]=await Promise.all([optional('/api/library'),optional('/api/admin/inbox'),optional(albumSeriesPath),optional('/api/admin/backup'),optional('/api/admin/ready')]);
 if(version!==navigation)return;
 const library=Number.isInteger(album?.totalPhotos)&&Number.isInteger(album?.totalEvents)?album:null;
 drawOverview(library,[inbox?.review,inbox?.held?.copy,inbox?.held?.frame,inbox?.held?.unsure].every(Number.isInteger)?inbox:null,groups?.available===false||(groups?.available===true&&Number.isInteger(groups.open))?groups:null,typeof copy?.running==='boolean'?copy:null);
 drawReady(ready);
}
