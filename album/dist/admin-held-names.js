/* Sort imports: names that the album suggests for a waiting photo. They are filled in once and marked. A click on a name
   takes it out, and nothing is sent before a button adds the photo. The album is told which of the names it had filled
   in itself, so that it never learns from its own suggestions. Loaded before admin.js and uses its page state when called. */
const HeldNames=(()=>{
 'use strict';
 const own=new Map();   // held photo -> names filled in here that nobody has taken out since
 const offered=p=>[...(p.names?.confirmed||[]),...(p.names?.sure||[])];
 const ready=()=>held.unsure.filter(p=>own.get(p.id)?.size&&heldEligible(p));
 return {
  /* Before the list is drawn. A photo that has been touched, even one left without names, is not filled in again. */
  fill(labels){
   for(const p of held.unsure){
    // A suggestion that the album has taken back leaves the card. If nobody had changed the card, it is filled in anew.
    const mine=own.get(p.id),who=heldPeople.get(p.id),old=mine&&who?[...mine].filter(id=>!p.names?.sure?.includes(id)):[];
    if(old.length){
     const untouched=[...who].every(id=>mine.has(id)||p.suggested?.includes(id));
     for(const id of old){mine.delete(id);who.delete(id)}
     if(untouched){heldPeople.delete(p.id);own.delete(p.id)}
    }
    const names=offered(p).filter(id=>labels.has(id));
    if(!names.length||heldPeople.has(p.id))continue;
    // The names on the card replace the ones that came with the photo, so those have to be there too.
    heldPeople.set(p.id,new Set([...(p.suggested||[]).filter(id=>labels.has(id)),...names]));
    own.set(p.id,new Set(p.names.sure.filter(id=>labels.has(id)&&!(p.suggested||[]).includes(id))));
   }
  },
  /* After every change. A name taken out and given again is the choice of a person. */
  update(){
   for(const [id,names] of own){
    const who=heldPeople.get(id);
    for(const name of names)if(!who?.has(name))names.delete(name);
    if(!who)own.delete(id);
   }
   for(const b of document.querySelectorAll('.held-card [data-person]'))
    b.classList.toggle('own',!!own.get(b.closest('.held-card').dataset.held)?.has(b.dataset.person));
  },
  note(p,labels){
   if(!p.names)return p.unread?'<small>The album has not looked at the faces on this photo yet. Names follow by themselves.</small>':'';
   if(!p.names.others&&!p.names.confirmed.length&&!p.names.sure.length&&!p.names.maybe.length)return '<small>The album found no face here that it can compare.</small>';
   const list=ids=>ids.filter(id=>labels.has(id)).map(id=>esc(labels.get(id))).join(', '),line=(text,ids)=>list(ids)?`<small class="held-own">${text} · ${list(ids)}</small>`:'';
   return line('Named in Confirm people',p.names.confirmed)+line('Suggested by the album, please check',p.names.sure)+
    line('Perhaps also, not filled in',p.names.maybe)+(p.names.others?`<small>Faces without a sure name · ${Number(p.names.others)}</small>`:'');
  },
  select:()=>ready().length?`<button type="button" class="text-button" data-held-own>Select photos with suggested names (${ready().length})</button>`:'',
  asks(chosen){
   const n=chosen.filter(p=>own.get(p.id)?.size).length;
   return n?'\n\n'+'Photos with names suggested by the album'+' · '+n+'\n'+'Check these names before you add the photos.':'';
  },
  sent:id=>own.get(id)?.size?{suggested:[...own.get(id)]}:{},
  pick(){for(const p of ready())heldSelected.add(p.id);updateHeld()},
  clear:()=>own.clear()
 };
})();
