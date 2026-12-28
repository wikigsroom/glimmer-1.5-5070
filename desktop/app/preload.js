const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('muse',{
 onState(fn){ipcRenderer.on('state',(_,s)=>fn(s));ipcRenderer.send('subscribe')},
 action:(name,data)=>ipcRenderer.invoke('action',name,data)
});
