/* KIZILVOX service worker — shows a push notification when KITTEN opens a channel,
   even while the app is closed. Works on iOS only when the page is added to the Home Screen. */
var CHANNELS=["MERIJAAN","JANEASK","ROOHEM"];
function b64(buf){var b=new Uint8Array(buf),s="";for(var i=0;i<b.length;i++)s+=String.fromCharCode(b[i]);return btoa(s);}
function hashRoom(name){return crypto.subtle.digest("SHA-256",new TextEncoder().encode("kizilvox-room:"+name)).then(function(h){return b64(h).replace(/[^A-Za-z0-9]/g,"").slice(0,24);});}
function nameForHash(hash){return Promise.all(CHANNELS.map(function(n){return hashRoom(n).then(function(h){return {n:n,h:h};});})).then(function(arr){for(var i=0;i<arr.length;i++){if(arr[i].h===hash)return arr[i].n;}return null;});}

self.addEventListener('install',function(e){ self.skipWaiting(); });
self.addEventListener('activate',function(e){ e.waitUntil(self.clients.claim()); });

self.addEventListener('push',function(e){
  var j={}; try{ j=(e.data&&e.data.json())||{}; }catch(_){}
  var name=j.name||null; var waiting=!!j.waiting; var paired=!!j.paired;
  var body;
  if(paired){ body=name?("KITTEN is online \u2014 tap to connect on "+name+"."):"KITTEN is online. Tap to connect."; }
  else if(waiting){ body=name?("KITTEN is waiting to reconnect on "+name+". Tap to join."):"KITTEN is waiting to reconnect. Tap to join."; }
  else { body=name?("KITTEN is connecting on "+name+". Tap to join."):"KITTEN is connecting. Tap to join."; }
  e.waitUntil(self.registration.showNotification("KIZILVOX",{
    body:body, tag:"kv-knock", renotify:true, data:{name:name},
    icon:"/icon-192.png", badge:"/icon-192.png", vibrate:[300,150,300]
  }));
});

self.addEventListener('notificationclick',function(e){
  e.notification.close();
  var name=e.notification.data&&e.notification.data.name;
  var target="/bear"+(name?("?join="+name):"");
  e.waitUntil(self.clients.matchAll({type:"window",includeUncontrolled:true}).then(function(list){
    for(var i=0;i<list.length;i++){ var c=list[i]; if(c.url.indexOf("/bear")>=0){ c.focus(); try{c.postMessage({kv:"join",name:name});}catch(_){} return; } }
    return self.clients.openWindow(target);
  }));
});
