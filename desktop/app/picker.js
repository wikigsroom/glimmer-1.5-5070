'use strict';
// Select-only combobox. Keep DOM focus on the trigger; editing a draft must not save it.
class Picker {
  static current = null;
  constructor(button, choices, commit) {
    this.button=button;
    this.choices=choices;
    this.commit=commit;
    this.value=button.querySelector('span');
    this.list=document.createElement('div');
    this.list.id=`${button.id}List`;
    this.list.className='popup';
    this.list.hidden=true;
    this.list.setAttribute('role','listbox');
    this.list.setAttribute('aria-labelledby',`${button.id}Label`);
    button.setAttribute('aria-haspopup','listbox');
    button.setAttribute('aria-controls',this.list.id);
    document.body.append(this.list);
    this.items=choices.map(({name,legacy,scope,summary},index)=>{
      const item=document.createElement('div');
      item.setAttribute('role','option');
      item.id=`${button.id}Option${index}`;
      item.innerHTML='<svg aria-hidden="true"><use href="#check"/></svg><span></span>';
      const title=item.querySelector('span');
      title.textContent=name;
      if (legacy) {
        const alias=document.createElement('em');
        alias.textContent=legacy;
        title.append(alias);
      }
      for (const [tag,content] of [['span',scope],['small',summary]]) {
        if (!content) continue;
        const label=document.createElement(tag);
        label.textContent=content;
        item.append(label);
      }
      item.onpointermove=e=>{
        if (e.pointerType==='touch') return;
        // Electron may deliver zero movement deltas even when the pointer changed rows.
        // Ignore stationary events caused by scrolling the list with the keyboard.
        if (e.clientX===this.x && e.clientY===this.y && this.list.classList.contains('keyboard')) return;
        this.x=e.clientX; this.y=e.clientY;
        this.highlight(index,false);
      };
      item.onclick=()=>this.choose(index);
      this.list.append(item);
      return item;
    });
    // Do not blur the trigger while using the list or its scrollbar.
    this.list.onmousedown=e=>{ if (e.button===0) e.preventDefault(); };
    button.onclick=()=>this.list.hidden?this.open():this.close();
    button.onkeydown=e=>this.key(e);
    button.onblur=()=>this.close();
  }
  sync(value,disabled) {
    if (disabled) this.close();
    this.button.disabled=disabled;
    const i=this.choices.findIndex(choice=>choice.id===value);
    if (i<0 || i===this.selected) return;
    this.selected=i;
    this.value.textContent=this.choices[i].name;
    this.button.value=String(value);
    this.items.forEach((item,j)=>item.setAttribute('aria-selected',String(i===j)));
    if (!this.list.hidden) this.highlight(i,true);
  }
  place() {
    const rect=this.button.getBoundingClientRect();
    if (!rect.width || rect.bottom<0 || rect.top>innerHeight) return this.close();
    const space=10, gap=5;
    const width=Math.min(Math.max(rect.width,this.button.id==='profile'?344:0),innerWidth-2*space);
    this.list.style.width=`${width}px`;
    this.list.style.left=`${Math.min(innerWidth-width-space,Math.max(space,rect.right-width))}px`;
    const below=innerHeight-space-rect.bottom-gap, above=rect.top-gap-space;
    const up=this.list.scrollHeight+2>below && above>below;
    this.list.style.maxHeight=`${Math.floor(up?above:below)}px`;
    this.list.style.top=`${up?rect.top-gap-this.list.offsetHeight:rect.bottom+gap}px`;
    this.list.dataset.side=up?'top':'bottom';
  }
  open(keyboard=false) {
    if (this.button.disabled || this.selected==null) return;
    Picker.current?.close();
    Picker.current=this;
    this.button.focus({preventScroll:true});
    this.button.setAttribute('aria-expanded','true');
    this.list.hidden=false;
    this.place();
    this.highlight(this.selected,keyboard);
    this.reveal();
  }
  reveal() {
    const item=this.items[this.active];
    const top=item.offsetTop-4, bottom=item.offsetTop+item.offsetHeight+4;
    if (top<this.list.scrollTop) this.list.scrollTop=top;
    else if (bottom>this.list.scrollTop+this.list.clientHeight) this.list.scrollTop=bottom-this.list.clientHeight;
  }
  highlight(index,keyboard) {
    if (this.list.hidden) return;
    this.active=Math.max(0,Math.min(index,this.items.length-1));
    this.items.forEach((item,i)=>item.classList.toggle('active',i===this.active));
    this.list.classList.toggle('keyboard',keyboard);
    this.button.setAttribute('aria-activedescendant',this.items[this.active].id);
    if (keyboard) this.reveal();
  }
  close() {
    if (this.list.hidden) return;
    this.button.setAttribute('aria-expanded','false');
    this.button.removeAttribute('aria-activedescendant');
    this.list.hidden=true;
    Picker.current=null;
  }
  choose(index) {
    if (this.button.disabled || this.list.hidden) return;
    this.close();
    if (this.selected!==index) this.commit(this.choices[index].id);
  }
  key(event) {
    const key=event.key;
    if (event.ctrlKey || event.metaKey) return;
    if (key==='Tab' || key==='Escape' || (event.altKey && key==='ArrowUp')) {
      if (!this.list.hidden && key!=='Tab') event.preventDefault();
      this.close();
      return;
    }
    if (!['Enter',' ','ArrowDown','ArrowUp','Home','End','PageUp','PageDown','F4'].includes(key)) return;
    event.preventDefault();
    if (event.repeat && ['Enter',' ','F4'].includes(key)) return;
    if (this.list.hidden) {
      this.open(true);
      if (!['Home','End'].includes(key)) return;
    }
    if (key==='Enter' || key===' ') return this.choose(this.active);
    if (key==='F4') return this.close();
    const i=this.active;
    this.highlight(({Home:0,End:this.items.length-1,ArrowUp:i-1,ArrowDown:i+1,PageUp:i-5,PageDown:i+5})[key],true);
  }
}
document.addEventListener('pointerdown',event=>{
  const picker=Picker.current;
  if (picker && !picker.button.contains(event.target) && !picker.list.contains(event.target)) picker.close();
},true);
window.addEventListener('blur',()=>Picker.current?.close());
window.addEventListener('resize',()=>{ Picker.current?.place(); Picker.current?.reveal(); });
