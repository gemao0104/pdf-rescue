  // The standalone browser regression suite uses the original file: route.
  function saveResult(blob,name){
    if(location.protocol==='file:'){download(blob,name);return Promise.resolve(true);}
    if(location.origin!=='https://toolman.invalid')throw Error('不允許的儲存來源');
    return new Promise((resolve,reject)=>{
      const u=URL.createObjectURL(blob);
      const finish=state=>{
        clearTimeout(timer);
        window.removeEventListener('toolman-save',receive);
        URL.revokeObjectURL(u);
        if(state==='ok'||state==='cancel')resolve(state==='ok');
        else reject(Error('無法確認檔案已儲存，請檢查目的資料夾。'));
      };
      const receive=e=>{if(e.detail?.url===u)finish(e.detail.state);};
      const timer=setTimeout(()=>finish('timeout'),15*60*1000);
      window.addEventListener('toolman-save',receive);
      const link=document.createElement('a');
      link.href=u;link.download=name;link.rel='noopener noreferrer';
      document.body.append(link);link.click();link.remove();
    });
  }
