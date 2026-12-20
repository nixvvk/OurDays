const test=require('node:test'),assert=require('node:assert/strict'),F=require('./dist/family-filter.js');
const pair={id:'pair',people:['Anna','Бенджамін Сміт']},trio={id:'trio',people:['Anna','Бенджамін Сміт','Mia']},single={id:'single',people:['Anna']};
test('any selected member allows other family in frame',()=>{for(const p of [pair,trio,single])assert.equal(F.matches(p,['anna','ben'],'any'),true);assert.equal(F.matches({people:['Mia']},['anna','ben'],'any'),false)});
test('all together means exact family composition',()=>{assert.equal(F.matches(pair,['anna','ben'],'all'),true);assert.equal(F.matches(trio,['anna','ben'],'all'),false);assert.equal(F.matches(single,['anna','ben'],'all'),false)});
test('all five together is different from any of all five',()=>{assert.equal(F.matches(pair,F.all(),'any'),true);assert.equal(F.matches(pair,F.all(),'all'),false);assert.equal(F.matches({selections:['Я','Бен','Мія','Лео','Зої']},F.all(),'all'),true)});
test('empty and unknown selections do not match',()=>{for(const mode of ['any','all']){assert.equal(F.matches(pair,[],mode),false);assert.equal(F.matches({people:['Stranger']},F.all(),mode),false)}});
test('source tags and Unicode aliases match',()=>assert.equal(F.matches({people:['Зої Сміт'],selections:['Я']},['anna','zoe'],'all'),true));
test('filter is per photo and preserves hidden state and cover',()=>{const event={cover:'trio',photos:[pair,trio,single],hiddenPhotos:['single']};assert.deepEqual(F.visible(event,['anna','ben'],'all').map(p=>p.id),['pair']);assert.equal(F.cover(event,['anna','ben'],'all').id,'pair');assert.equal(event.cover,'trio');assert.deepEqual(F.visible(event,['anna'],'any').map(p=>p.id),['pair','trio'])});

test('removing a whole event hides every photo and restoration preserves individual removals',()=>{const event={photos:[pair,trio,single],hiddenPhotos:['single'],deleted:true};assert.deepEqual(F.visible(event,F.all()),[]);assert.equal(F.cover(event,F.all()),undefined);event.deleted=false;assert.deepEqual(F.visible(event,F.all()).map(p=>p.id),['pair','trio']);assert.equal(event.photos.length,3)});

test('groups derive defaults from kind, hide friends-only photos, keep mixed and untagged photos, and honour unnamed pets',()=>{
 const mixed=F.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],kind:'person'},
   {id:'ben',name:{en:'Ben'},aliases:['Ben'],kind:'person',group:'family'},
   {id:'nana',name:{en:'Nana'},aliases:['Nana'],kind:'person',group:'relatives'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],kind:'person',group:'friends'},
   {id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet'}
  ]
 });
 assert.deepEqual(mixed.members.map(m=>[m.id,m.group]),[
  ['anna','family'],['ben','family'],['nana','relatives'],['sam','friends'],['rex','pets']
 ]);
 assert.deepEqual(mixed.nonEmptyGroups(),['family','relatives','friends','pets']);
 const prefs=mixed.defaultPrefs();
 assert.deepEqual(prefs,{excludedGroups:['friends'],members:{}});
 const selected=mixed.selectedFromPrefs(prefs);
 assert.deepEqual(selected,['anna','ben','nana','rex']);
 const friendOnly={id:'f1',people:['Sam']};
 const friendWithMom={id:'f2',people:['Sam','Anna']};
 const landscape={id:'l1',people:[]};
 const unnamedPet={id:'p1',people:[],pet:true};
 assert.equal(mixed.matches(friendOnly,selected,'groups',prefs),false);
 assert.equal(mixed.matches(friendWithMom,selected,'groups',prefs),true);
 assert.equal(mixed.matches(landscape,selected,'groups',prefs),true);
 assert.equal(mixed.matches(unnamedPet,selected,'groups',prefs),true);
 // Turning off pets hides unnamed pet photos while keeping untagged landscapes.
 const noPets=mixed.toggleGroup('pets',prefs);
 assert.equal(mixed.matches(unnamedPet,mixed.selectedFromPrefs(noPets),'groups',noPets),false);
 assert.equal(mixed.matches(landscape,mixed.selectedFromPrefs(noPets),'groups',noPets),true);
 // Turning off every group hides all tagged photos while keeping untagged landscapes.
 let none=prefs;
 for(const g of ['family','relatives','pets'])none=mixed.toggleGroup(g,none);
 const noneSelected=mixed.selectedFromPrefs(none);
 assert.deepEqual(noneSelected,[]);
 assert.equal(mixed.matches(friendWithMom,noneSelected,'groups',none),false);
 assert.equal(mixed.matches(landscape,noneSelected,'groups',none),true);
});

test('relatives and friends kept out of the album leave its filter, family and pets never do',()=>{
 const name=n=>({en:n});
 const f=F.fromSettings({site:{sourceLanguage:'en'},members:[
  {id:'mia',name:name('Mia'),aliases:[],group:'family',album:false},
  {id:'kim',name:name('Kim'),aliases:['Kim K'],group:'friends',album:false},
  {id:'ivy',name:name('Ivy'),aliases:[],group:'relatives'},
  {id:'rex',name:name('Rex'),aliases:[],kind:'pet',group:'pets',album:false}]});
 assert.deepEqual(f.all(),['mia','ivy','rex']);
 assert.deepEqual(f.groupMembers('friends'),[]);
 assert.equal(f.matches({people:['Kim K']},f.all(),'any'),false);
});
test('stored exclusions survive new members, partial toggles canonicalize cleanly, and broken storage falls back',()=>{
 const base=F.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],group:'family'},
   {id:'ben',name:{en:'Ben'},aliases:['Ben'],group:'family'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends'}
  ]
 });
 // Empty group (relatives, pets) omitted.
 assert.deepEqual(base.nonEmptyGroups(),['family','friends']);
 let prefs=base.defaultPrefs();
 // Partial toggle on family: turning off Ben keeps family partial (1 of 2).
 prefs=base.toggleMember('ben',prefs);
 assert.deepEqual(base.groupState('family',prefs),{group:'family',total:2,on:1,state:'partial'});
 assert.deepEqual(prefs,{excludedGroups:['friends'],members:{ben:false}});
 // Toggling partial group turns the whole group back on and clears per-member overrides.
 prefs=base.toggleGroup('family',prefs);
 assert.deepEqual(prefs,{excludedGroups:['friends'],members:{}});
 assert.deepEqual(base.groupState('family',prefs),{group:'family',total:2,on:2,state:'on'});
 // Persist to a storage stub, then add a new family member and a new friend: new family member is ON, new friend stays OFF.
 const mem=new Map();
 const store={getItem:k=>mem.get(k)??null,setItem:(k,v)=>mem.set(k,String(v))};
 assert.equal(base.writePrefs(prefs,store),true);
 const expanded=F.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],group:'family'},
   {id:'ben',name:{en:'Ben'},aliases:['Ben'],group:'family'},
   {id:'mia',name:{en:'Mia'},aliases:['Mia'],group:'family'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends'},
   {id:'pat',name:{en:'Pat'},aliases:['Pat'],group:'friends'}
  ]
 });
 const reloaded=expanded.readPrefs(store);
 assert.deepEqual(expanded.selectedFromPrefs(reloaded),['anna','ben','mia']);
 // Throwing storage falls back to default without throwing.
 const broken={getItem(){throw Error('blocked')},setItem(){throw Error('blocked')}};
 assert.deepEqual(expanded.readPrefs(broken),{excludedGroups:['friends'],members:{}});
 assert.equal(expanded.writePrefs(reloaded,broken),false);

 // Corrupt but readable JSON and wrong field types fall back safely to defaults.
 for(const bad of ['{bad','null','[]','42',JSON.stringify({excludedGroups:'friends',members:['anna']})]){
  const corrupt={getItem:()=>bad};
  assert.deepEqual(expanded.readPrefs(corrupt),{excludedGroups:['friends'],members:{}});
 }
 // Wrong-typed members entries are ignored while valid booleans survive.
 const partialBad={getItem:()=>JSON.stringify({excludedGroups:['friends','bogus'],members:{anna:'yes',ben:false}})};
 assert.deepEqual(expanded.readPrefs(partialBad),{excludedGroups:['friends'],members:{ben:false}});
});

test('group mode respects hidden photos, deleted events, and event cover selection, and leaving a link starts from on-screen selection',()=>{
 const ff=F.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],group:'family'},
   {id:'ben',name:{en:'Ben'},aliases:['Ben'],group:'family'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends'},
   {id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet',group:'pets'}
  ]
 });
 const event={
  id:'ev1',
  cover:'p-hidden',
  hiddenPhotos:['p-hidden'],
  photos:[
   {id:'p-hidden',people:['Anna']},
   {id:'p-friend',people:['Sam']},
   {id:'p-anna',people:['Anna']},
   {id:'p-pet',people:[],pet:true},
   {id:'p-land',people:[]}
  ]
 };
 const defPrefs=ff.defaultPrefs();
 const defSel=ff.selectedFromPrefs(defPrefs);
 // Hidden photo is excluded even though Anna is enabled; cover skips hidden and friend photos to pick p-anna.
 assert.deepEqual(ff.visible(event,defSel,'groups',defPrefs).map(p=>p.id),['p-anna','p-pet','p-land']);
 assert.equal(ff.cover(event,defSel,'groups',defPrefs).id,'p-anna');
 // Deleted event returns zero photos and no cover in group mode.
 const deletedEvent={...event,deleted:true};
 assert.deepEqual(ff.visible(deletedEvent,defSel,'groups',defPrefs),[]);
 assert.equal(ff.cover(deletedEvent,defSel,'groups',defPrefs),undefined);
 // Leaving a link (?match=groups&people=anna): Family shows 1 of 2; clicking Family turns Family ON (not OFF!).
 const fromSingle=ff.prefsFromSelection(['anna']);
 assert.deepEqual(ff.groupState('family',fromSingle),{group:'family',total:2,on:1,state:'partial'});
 const afterFamilyClick=ff.toggleGroup('family',fromSingle);
 assert.deepEqual(ff.groupState('family',afterFamilyClick),{group:'family',total:2,on:2,state:'on'});
 assert.ok(ff.selectedFromPrefs(afterFamilyClick).includes('anna'));
 assert.ok(ff.selectedFromPrefs(afterFamilyClick).includes('ben'));
 // Leaving "Show added photos" (all members on screen): clicking Friends turns Friends OFF (not ON!).
 const fromAll=ff.prefsFromSelection(ff.all());
 assert.deepEqual(ff.groupState('friends',fromAll),{group:'friends',total:1,on:1,state:'on'});
 const afterFriendsClick=ff.toggleGroup('friends',fromAll);
 assert.deepEqual(ff.groupState('friends',afterFriendsClick),{group:'friends',total:1,on:0,state:'off'});
 assert.ok(!ff.selectedFromPrefs(afterFriendsClick).includes('sam'));
});
