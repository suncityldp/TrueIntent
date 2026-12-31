// Same-origin packaged workbench. Never put drafts or model credentials in a URL.
(() => {
  const frame = $("xhsFrame"), status = $("xhsStatus"), reconnect = $("xhsReconnect");
  let server, generation = 0;
  async function connect() {
    const token = ++generation;
    let next;
    try { next = getServerUrl(); }
    catch (e) { status.textContent=e.message; return; }
    if (next===server) {
      frame.hidden=false;
      reconnect.hidden=true;
      status.textContent="当前工作台 " + server;
      return;
    }
    try {
      const res = await fetch(next + "/api/health",{redirect:"error",signal:AbortSignal.timeout(6000)});
      if(!res.ok)throw Error();
      if(token!==generation || next!==getServerUrl())return;
      if(server&&!confirm("切换工作台会关闭当前图文草稿。确认切换？"))return;
      server=next;
      frame.src="xhs-ui/xhs-sidebar.html?server="+encodeURIComponent(next);
      frame.hidden=false;
      reconnect.hidden=true;
      status.textContent="当前工作台 " + server;
    } catch {
      if(token!==generation)return;
      reconnect.hidden=false;
      status.textContent="请启动本机工作台，在上方连接设置中核对地址。试用脚本默认使用 http://127.0.0.1:8019";
    }
  }
  function switchTab(notes){
    $("xhsMode").setAttribute("aria-pressed",String(notes));
    $("videoMode").setAttribute("aria-pressed",String(!notes));
    $("xhsArea").hidden=!notes;
    $("videoArea").hidden=notes;
    if(notes)void connect();
  }
  $("xhsMode").onclick=()=>switchTab(true);
  $("videoMode").onclick=()=>switchTab(false);
  reconnect.onclick=connect;
  $("serverUrl").addEventListener("input",()=>{
    generation++;
    frame.hidden=true;
    status.textContent="地址已修改。确认连接后再继续。";
    reconnect.hidden=false;
  });
  $("readNote").onclick=async()=>{
    try {
      const token=generation;
      if(!server||frame.hidden||getServerUrl()!==server)throw Error();
      const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
      const [{result}]=await chrome.scripting.executeScript({
        target:{tabId:tab.id},
        func:()=>({
          title:(document.querySelector('meta[property="og:title"]')?.content||document.title).trim(),
          body:window.getSelection().toString().trim()
        })
      });
      if(token!==generation)return;
      if(result.title.length>180||result.body.length>20000){
        status.textContent="标题或选区过长，请精简后粘贴。";return;
      }
      const accepted=!frame.contentDocument.dispatchEvent(new CustomEvent("xhs-read",{detail:result,cancelable:true}));
      status.textContent=accepted?"已填入网页标题和选区。核对后再诊断。":"未替换草稿。请确认图文面板已就绪。";
    }catch{
      status.textContent="请连接本机工作台，在普通网页点击扩展图标后读取，或直接粘贴。";
    }
  };
})();
