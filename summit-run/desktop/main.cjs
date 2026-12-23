// Ember Pass for Windows. Opens the unmodified game files from ./game in a window. Works offline.
const {app,BrowserWindow,Menu,powerSaveBlocker,protocol,screen,session,shell}=require('electron');
const fs=require('node:fs/promises'),path=require('node:path');
const GAME=path.join(__dirname,'game'),HOME='app://ember-pass/index.html';
const MIME={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.webp':'image/webp','.txt':'text/plain; charset=utf-8'};

// Laptops with two graphics chips: ask for the fast one.
app.commandLine.appendSwitch('force_high_performance_gpu');
app.commandLine.appendSwitch('disable-background-networking');app.commandLine.appendSwitch('disable-component-update');
app.setAppUserModelId('com.emberpass.game');
// A real origin, so modules load and best times, ghosts and settings are kept between runs.
protocol.registerSchemesAsPrivileged([{scheme:'app',privileges:{standard:true,secure:true,supportFetchAPI:true,codeCache:true}}]);

async function serve(req){
  const u=new URL(req.url),f=path.normalize(path.join(GAME,decodeURIComponent(u.pathname)));
  if(u.host!=='ember-pass'||!f.startsWith(GAME+path.sep))return new Response('',{status:403});
  try{return new Response(await fs.readFile(f),{headers:{'Content-Type':MIME[path.extname(f)]||'application/octet-stream','X-Content-Type-Options':'nosniff'}});}
  catch{return new Response('',{status:404});}
}

let win;
function open(){
  const a=screen.getPrimaryDisplay().workAreaSize;
  win=new BrowserWindow({width:Math.min(1600,a.width),height:Math.min(900,a.height),minWidth:640,minHeight:400,show:false,backgroundColor:'#0b0b0c',title:'Ember Pass',icon:path.join(__dirname,'icon.png'),autoHideMenuBar:true,
    webPreferences:{contextIsolation:true,sandbox:true,nodeIntegration:false,spellcheck:false,devTools:false}});
  win.once('ready-to-show',()=>{win.maximize();win.show();});
  const c=win.webContents;
  c.setWindowOpenHandler(({url})=>{if(/^https:\/\//.test(url))shell.openExternal(url);return{action:'deny'};});
  c.on('will-navigate',e=>{if(!e.url.startsWith('app://ember-pass/'))e.preventDefault();});
  c.on('before-input-event',(e,k)=>{if(k.type==='keyDown'&&!k.isAutoRepeat&&(k.key==='F11'||(k.alt&&k.key==='Enter'))){win.setFullScreen(!win.isFullScreen());e.preventDefault();}});
  // The photo screen says "right-click the picture to save", which a browser does by itself and an app must provide.
  c.on('context-menu',(e,p)=>{if(p.mediaType==='image')Menu.buildFromTemplate([{label:'Save picture as...',click:()=>c.downloadURL(p.srcURL)}]).popup({window:win});});
  win.loadURL(HOME);
}
if(!app.requestSingleInstanceLock())app.quit();
else{
  app.on('second-instance',()=>{if(win){if(win.isMinimized())win.restore();win.focus();}});
  app.whenReady().then(()=>{
    Menu.setApplicationMenu(null);protocol.handle('app',serve);
    const s=session.defaultSession;s.setSpellCheckerEnabled(false);s.setSpellCheckerLanguages([]);// otherwise a dictionary is downloaded
    s.setPermissionRequestHandler((w,p,ok)=>ok(p==='fullscreen'||p==='pointerLock'));
    s.on('will-download',(e,d)=>d.setSaveDialogOptions({title:'Save picture',defaultPath:path.join(app.getPath('pictures'),`ember-pass-${new Date().toISOString().slice(0,19).replace(/\D/g,'')}.png`),filters:[{name:'PNG picture',extensions:['png']}]}));
    powerSaveBlocker.start('prevent-display-sleep');open();
  });
  app.on('window-all-closed',()=>app.quit());
}
