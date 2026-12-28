// Each workspace uses its own ephemeral WebKit data store. Persist UI choices alone.
(function(){
  const saved = __SAVED__;
  const persistent = key => key.startsWith("mdview-") && !key.includes("draft");
  for (const [key,value] of Object.entries(saved))
    if (persistent(key) && localStorage.getItem(key) === null) localStorage.setItem(key, value);
  function persist(key, value) {
    if (!persistent(key) || value === "full-access") return;
    fetch("/__mdview/preferences", {method:"POST", keepalive:true, redirect:"error",
      headers:{"Content-Type":"application/json","X-Mdview-Token":__TOKEN__},
      body:JSON.stringify([key,value])}).catch(()=>{});
  }
  const set = Storage.prototype.setItem, remove = Storage.prototype.removeItem;
  Storage.prototype.setItem = function(key, value){
    set.call(this,key,value);
    if (this === localStorage) persist(key,String(value));
  };
  Storage.prototype.removeItem = function(key){
    remove.call(this,key);
    if (this === localStorage) persist(key,null);
  };
})();
