// The sentence on the card "Private content": why auto-hide is still on after a change, or why it went off.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');

/** The real card of both pages. Everything beside this sentence and the audit line is empty. */
function card(lang,audit){
 const src=fs.readFileSync(__dirname+(lang==='uk'?'/dist/admin.uk.js':'/dist/admin.js'),'utf8');
 const part=start=>{const a=src.indexOf(start);assert.ok(a>=0,start);return src.slice(a,src.indexOf('\n}',a)+2)};
 const box={innerHTML:''},nothing=()=>'';
 const ctx={$:id=>id==='#training-cards'?box:null,esc:String,Locale:{locale:lang},TRAINING_MODULES:['nudity'],TRAINING_LABELS:{nudity:'Private'},
  trainingState:{jobs:{},modules:[{module:'nudity',audit,rounds:1,answers:10,pending:0}]},faceRevisionRetryCounts:()=>[],normalizeFailures:()=>[],
  indexReadyForReview:false,processingFailures:null,trainingReaderNote:nothing,trainingStartingNote:nothing,nuditySensitivityLine:nothing};
 vm.runInNewContext([part('const AUTO_HIDE_WHY={'),part('function canStartTrainingAudit('),part('function trainingAuditLine('),
  part('function drawTrainingCards('),'drawTrainingCards()'].join('\n'),ctx);
 return box.innerHTML;
}
const WORDS={
 kept:['Auto-hide stays on','Автоприховування працює далі'],limits:['the limits changed','межі змінилися'],
 answer:['brought one of its photos back','повернув одне з його фото'],earlier:['an earlier rule was restored','відновлено попереднє правило'],
 reader:['the private content reader is not available','зчитувач приватного вмісту недоступний'],backup:['restored from a backup','з резервної копії']
};
for(const [n,lang] of ['en','uk'].entries()){
 test(lang+' the card says in one sentence why auto-hide is on or off',()=>{
  for(const [why,words] of Object.entries(WORDS)){
   const html=card(lang,{state:why==='kept'?'passed':'none',enabled:why==='kept',checked:60,planned:60,candidates:80,errors:0,bound:.04,target:.05,why});
   assert.equal(html.split('data-auto-hide-why').length,2,why);
   assert.ok(html.includes(words[n]),why);
  }
 });
 test(lang+' nothing is said without a reason, or with one that this page does not know',()=>{
  for(const why of [undefined,'something'])assert.ok(!card(lang,{state:'none',candidates:80,why}).includes('data-auto-hide-why'));
 });
}
