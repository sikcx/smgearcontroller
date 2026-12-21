/* Extra control-centre tools. Raw values remain unitless until hardware calibration is verified. */
const byId=id=>document.getElementById(id);
const readSettings=async()=>{try{return await (await fetch('/api/settings')).json()}catch{return {}}};
let extraSettings={};
async function loadExtraSettings(){extraSettings=await readSettings()}
async function persistExtraSettings(){const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(extraSettings)});if(!r.ok)throw Error('Could not save settings')}
async function loadCalibration(){try{const r=await fetch('/api/calibration');byId('calSaved').textContent=JSON.stringify(await r.json(),null,2)}catch(e){byId('calSaved').textContent=e.message}}
async function runCalibration(){
 const samples=[],seen=new Set();
 byId('calProgress').textContent='Capturing';
 byId('calMessage').textContent='Hold the controller still. Collecting raw samples…';
 try{
  for(let i=0;i<20;i++){
   const d=await (await fetch('/api/upstream/telemetry',{cache:'no-store'})).json();
   for(const s of (d.telemetry?.samples||[])){
    if(Number.isInteger(s.timestamp_raw)&&!seen.has(s.timestamp_raw)){
     seen.add(s.timestamp_raw);samples.push(s);
    }
   }
   byId('calProgress').textContent=Math.round((i+1)*5)+'%';
   await new Promise(resolve=>setTimeout(resolve,250));
  }
  if(samples.length<12)throw Error('Not enough fresh samples. Check the controller connection.');
  const r=await fetch('/api/calibration',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({samples,require_stationary:true})});
  const d=await r.json();
  if(!r.ok)throw Error(d.error||'Calibration failed');
  byId('calSaved').textContent=JSON.stringify(d.calibration,null,2);
  byId('calProgress').textContent='Saved';
  byId('calMessage').textContent=samples.length+' samples captured. Gyro offsets apply to air mouse output.';
 }catch(e){byId('calProgress').textContent='Failed';byId('calMessage').textContent=e.message}
}
async function calibrateGyro(){
 const samples=[], seen=new Set();byId('airStatus').textContent="Calibrating for 5 seconds — place the controller on a stable surface and don't touch it…";
 const end=Date.now()+5000;
 try{
  while(Date.now()<end){
   const d=await (await fetch('/api/upstream/telemetry',{cache:'no-store'})).json();
   for(const s of (d.telemetry?.samples||[])){if(s?.gyroscope_raw&&s?.accelerometer_raw&&Number.isInteger(s.timestamp_raw)&&!seen.has(s.timestamp_raw)){seen.add(s.timestamp_raw);samples.push(s)}}
   await new Promise(resolve=>setTimeout(resolve,100));
  }
  if(samples.length<12)throw Error('Not enough fresh IMU samples. Check the controller connection.');
  const axes=['x','y','z'];
  const noise=Object.fromEntries(axes.map(axis=>{
   const values=samples.map(s=>Number(s.gyroscope_raw[axis])).filter(Number.isFinite);
   const mean=values.reduce((a,b)=>a+b,0)/values.length;
   const sigma=Math.sqrt(values.reduce((sum,v)=>sum+(v-mean)**2,0)/values.length);
   return [axis,sigma];
  }));
  const r=await fetch('/api/calibration',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({samples:samples.slice(-500),require_stationary:true})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Calibration failed');
  const noiseText=axes.map(axis=>axis.toUpperCase()+' '+noise[axis].toFixed(1)).join(' · ');
  byId('airStatus').textContent='Calibration saved · '+samples.length+' samples. Gyro noise σ (raw counts): '+noiseText+'. Higher spread usually means the controller moved during capture; retry while fully still if needed.';
 }catch(e){byId('airStatus').textContent='Calibration failed: '+e.message}
}
async function loadAirMouse(){await loadExtraSettings();const a=extraSettings.air_mouse||{};byId('airEnabled').checked=!!a.enabled;byId('airSens').value=Math.min(10,a.sensitivity??1);byId('airSensX').value=Math.min(10,a.x_sensitivity??1);byId('airSensY').value=Math.min(10,a.y_sensitivity??1);byId('airCurve').value=a.response_curve??1;byId('airSpeed').value=a.max_speed??1800;byId('airSmooth').value=a.smoothing??0.15;byId('airDeadzone').value=a.deadzone??12;byId('airInvertX').checked=!!a.invert_x;byId('airInvertY').checked=!!a.invert_y;byId('airBtnTrigger').value=a.mouse_buttons?.trigger||'BTN_LEFT';byId('airBtnClick').value=a.mouse_buttons?.click||'BTN_RIGHT';byId('airAxisX').value=a.horizontal_axis||'z';byId('airAxisY').value=a.vertical_axis||'x';updateAirLabels()}
function updateAirLabels(){byId('airSensOut').textContent=Number(byId('airSens').value).toFixed(2)+'×';byId('airCurveOut').textContent=Number(byId('airCurve').value).toFixed(2);byId('airSpeedOut').textContent=Number(byId('airSpeed').value)+' px/s'}
async function saveAirMouse(){extraSettings.air_mouse={enabled:byId('airEnabled').checked,sensitivity:Number(byId('airSens').value),x_sensitivity:Number(byId('airSensX').value),y_sensitivity:Number(byId('airSensY').value),response_curve:Number(byId('airCurve').value),max_speed:Number(byId('airSpeed').value),smoothing:Number(byId('airSmooth').value),deadzone:Number(byId('airDeadzone').value),invert_x:byId('airInvertX').checked,invert_y:byId('airInvertY').checked,mouse_buttons:{trigger:byId('airBtnTrigger').value,click:byId('airBtnClick').value},horizontal_axis:byId('airAxisX').value,vertical_axis:byId('airAxisY').value};try{await persistExtraSettings();byId('gyroPreview').textContent=byId('airEnabled').checked?'Saved. Gyro mouse enabled; move the controller to move the pointer.':'Saved. Gyro mouse disabled.';refreshAirMouseStatus()}catch(e){alert(e.message)}}
['airSens','airCurve','airSpeed'].forEach(id=>byId(id).addEventListener('input',updateAirLabels));
async function refreshAirMouseStatus(){try{const d=await (await fetch('/api/airmouse/status')).json();const el=byId('airStatus');if(el)el.textContent=d.error?'Output error: '+d.error:d.active?'Active · '+(d.device||'uinput device'):d.available===false?'Unavailable · install python-evdev / check /dev/uinput':'Waiting for enabled setting and fresh IMU packets'}catch(e){byId('airStatus').textContent=e.message}}
async function loadGamepad(){await loadExtraSettings();const g=extraSettings.gamepad||{};byId('gameLayout').value=g.layout||'standard';byId('gameDeadzone').value=g.deadzone??.08}
async function saveGamepad(){extraSettings.gamepad={enabled:false,layout:byId('gameLayout').value,deadzone:Number(byId('gameDeadzone').value)};try{await persistExtraSettings();byId('gameSaveState').textContent='Preferences saved locally. Virtual output remains disabled.'}catch(e){byId('gameSaveState').textContent=e.message}}
async function loadDiagnostics(){try{const r=await fetch('/api/diagnostics');const d=await r.json();if(!r.ok)throw Error(d.error||'Diagnostics unavailable');byId('diagPlatform').textContent=d.platform+' · Python '+d.python+' · controller daemon '+(d.daemon.daemon_reachable?'reachable':'offline');byId('diagChecks').innerHTML=Object.entries(d.checks).map(([name,v])=>'<div class="device"><b>'+String(name).replace(/[&<>]/g,'')+'</b><span class="tag '+(v.ok?'green':'')+'">'+(v.ok?'Available':'Unavailable')+'</span><span class="tiny">'+String(v.stdout||v.stderr||'').replace(/[&<>]/g,' ')+'</span></div>').join('')}catch(e){byId('diagPlatform').textContent=e.message}}
function updateFeatureTelemetry(d){const t=d?.telemetry;if(!t)return;const sample=t.samples?.[0];const g=sample?.gyroscope_raw;const a=sample?.accelerometer_raw;if(g&&byId('gyroX')){const tune=extraSettings.air_mouse||{};const x=g.x*(tune.invert_x?-1:1)*(tune.sensitivity||1),y=g.y*(tune.invert_y?-1:1)*(tune.sensitivity||1);byId('gyroX').textContent=Math.round(x);byId('gyroY').textContent=Math.round(y);byId('gyroZ').textContent=Math.round(g.z);byId('gyroPreview').textContent='Scaled raw preview · X '+Math.round(x)+' · Y '+Math.round(y)+' · Z '+Math.round(g.z)+' · unitless'}if(g&&byId('gyroValues'))byId('gyroValues').textContent='X '+g.x+' · Y '+g.y+' · Z '+g.z;if(a&&byId('accelValues'))byId('accelValues').textContent='X '+a.x+' · Y '+a.y+' · Z '+a.z;if(t.touchpad&&byId('touchX')){byId('touchX').textContent=t.touchpad.x_raw;byId('touchY').textContent=t.touchpad.y_raw;const dot=byId('touchDot');if(dot){const px=Math.max(0,Math.min(1023,Number(t.touchpad.x_raw)||0))/1023*100,py=Math.max(0,Math.min(1023,Number(t.touchpad.y_raw)||0))/1023*100;dot.style.left=px+'%';dot.style.top=(100-py)+'%';dot.style.opacity=Number(t.touchpad.state_raw)?'1':'.25'}}if(byId('buttonMonitor'))byId('buttonMonitor').innerHTML=Object.entries(t.buttons||{}).map(([n,on])=>'<div class="device"><b>'+n.replace(/_/g,' ')+'</b><span class="tag '+(on?'green':'')+'">'+(on?'PRESSED':'released')+'</span></div>').join('')}
async function loadMappings(){await loadExtraSettings();const m=extraSettings.mappings||{};for(const k of ['trigger','touchpad_click','home','back','volume_up','volume_down']){const el=byId('map_'+k);if(el)el.value=m[k]||'DISABLED'}}
async function saveMappings(){const m={};for(const k of ['trigger','touchpad_click','home','back','volume_up','volume_down'])m[k]=byId('map_'+k).value;extraSettings.mappings=m;try{await persistExtraSettings();byId('mappingState').textContent='Mapping profile saved locally. Restart/apply support is not wired into upstream yet.'}catch(e){byId('mappingState').textContent=e.message}}
document.querySelectorAll('.nav').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.page==='calibration')loadCalibration();if(b.dataset.page==='mapping')loadMappings();if(b.dataset.page==='diagnostics')loadDiagnostics();if(b.dataset.page==='airmouse')loadAirMouse();if(b.dataset.page==='gamepad')loadGamepad()}));
loadExtraSettings();
setInterval(async()=>{if(!byId('page-airmouse')?.classList.contains('active')&&!byId('page-gamepad')?.classList.contains('active')&&!byId('page-sensors')?.classList.contains('active'))return;try{const d=await (await fetch('/api/upstream/telemetry')).json();updateFeatureTelemetry(d);if(byId('page-airmouse')?.classList.contains('active'))refreshAirMouseStatus()}catch{}},1500);


let recorderOn=false, recorderData=[], lastButtons={}, buttonEvents=[], lastEventAt=0;
async function refreshHistory(){try{const r=await fetch('/api/upstream/history');const d=await r.json();const items=d.history||[];byId('recBuffer').textContent=items.length+' / 600';if(items.length){const snap=await (await fetch('/api/upstream/telemetry')).json();byId('recRate').textContent=(snap.packets_per_second||0).toFixed(1)+'/s';drawGyroChart(items.slice(-120));if(recorderOn){recorderData=items.slice(-600);byId('recCount').textContent=recorderData.length;byId('captureInfo').textContent='Recording active. '+recorderData.length+' packets buffered from the daemon stream.'}detectButtonEvents(items)}else{byId('recRate').textContent='—';byId('captureInfo').textContent='No upstream packets received yet. Wake the controller and check daemon status.'}}catch(e){byId('captureInfo').textContent=e.message}}
function drawGyroChart(items){const vals=items.map(x=>x.telemetry?.samples?.[0]?.gyroscope_raw).filter(Boolean);if(!vals.length)return;const axes=['x','y','z'];const flat=vals.flatMap(v=>axes.map(a=>Number(v[a])));const max=Math.max(1,...flat.map(Math.abs));const paths=axes.map((axis,i)=>{const pts=vals.map((v,n)=>{const x=12+n*616/Math.max(1,vals.length-1),y=90-(Number(v[axis])/max)*72;return (n?'L':'M')+x.toFixed(1)+' '+y.toFixed(1)}).join(' ');return '<path d="'+pts+'" fill="none" stroke="'+['#bd9aff','#69e1dc','#75dfa8'][i]+'" stroke-width="2" stroke-linecap="round"/>'}).join('');byId('gyroChart').innerHTML='<path d="M0 90H640" stroke="#57436f" stroke-dasharray="4 5"/>'+paths+'<text x="12" y="14" fill="#a99bbd" font-size="10">±'+Math.round(max)+' raw counts</text>'}
function detectButtonEvents(items){for(const item of items){if(Number(item.at)<=lastEventAt)continue;lastEventAt=Number(item.at);const b=item.telemetry?.buttons;if(!b)continue;for(const [name,pressed] of Object.entries(b)){if(lastButtons[name]!==undefined&&lastButtons[name]!==pressed){buttonEvents.unshift({at:item.at,name,pressed});buttonEvents=buttonEvents.slice(0,30)}lastButtons[name]=pressed}}byId('eventTimeline').innerHTML=buttonEvents.length?buttonEvents.map(e=>'<div class="device"><b>'+e.name.replace(/_/g,' ')+'</b><span class="tag '+(e.pressed?'green':'')+'">'+(e.pressed?'PRESSED':'released')+'</span><span class="tiny">'+new Date(e.at*1000).toLocaleTimeString()+'</span></div>').join(''):'No button changes yet.'}
function startRecording(){recorderOn=true;recorderData=[];buttonEvents=[];lastButtons={};lastEventAt=0;byId('recState').textContent='Recording';byId('recCount').textContent='0';refreshHistory()}
function stopRecording(){recorderOn=false;byId('recState').textContent='Stopped';byId('captureInfo').textContent='Stopped. '+recorderData.length+' packets captured in the browser session. Export JSON or CSV.'}
function downloadCapture(kind){const rows=recorderData.length?recorderData:[];if(!rows.length){byId('captureInfo').textContent='No captured packets to export. Start recording while BLE notifications are arriving.';return}let body,mime,name;if(kind==='csv'){const header=['timestamp','packet_size','battery_raw','button_mask','touch_state','touch_x_raw','touch_y_raw','accel_x','accel_y','accel_z','gyro_x','gyro_y','gyro_z'];const lines=rows.map(row=>{const t=row.telemetry||{},a=t.samples?.[0]?.accelerometer_raw||{},g=t.samples?.[0]?.gyroscope_raw||{};return [row.at,t.packet_size,t.battery_raw,t.button_mask,t.touchpad?.state_raw,t.touchpad?.x_raw,t.touchpad?.y_raw,a.x,a.y,a.z,g.x,g.y,g.z].join(',')});body=[header.join(','),...lines].join('\n');mime='text/csv';name='gearvr-telemetry.csv'}else{body=JSON.stringify({format:'gearvr-telemetry-capture-v1',captured_at:new Date().toISOString(),packets:rows},null,2);mime='application/json';name='gearvr-telemetry.json'}const blob=new Blob([body],{type:mime});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url)}
async function exportBackup(){try{const d=await (await fetch('/api/export')).json();const blob=new Blob([JSON.stringify(d,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='gearvr-control-center-backup.json';a.click();URL.revokeObjectURL(url);byId('backupState').textContent='Backup exported.'}catch(e){byId('backupState').textContent=e.message}}
async function importBackup(){const file=byId('backupFile').files[0];if(!file){byId('backupState').textContent='Choose a JSON backup file first.';return}if(!confirm('Restore this backup? Existing saved dashboard settings and profiles will be replaced.'))return;try{const parsed=JSON.parse(await file.text());const r=await fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(parsed)});const d=await r.json();if(!r.ok)throw Error(d.error||'Restore failed');byId('backupState').textContent=d.message;await loadExtraSettings()}catch(e){byId('backupState').textContent=e.message}}
document.querySelectorAll('.nav').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.page==='recorder')refreshHistory()}));
setInterval(()=>{if(byId('page-recorder')?.classList.contains('active'))refreshHistory()},1000);


const KEYBOARD_BUTTONS=['trigger','click','home','back','vol_up','vol_down'];
const KEYBOARD_KEY_RE=/^KEY_[A-Z0-9_]+$/;
async function loadKeyboardBindings(){
 try{
  const cfg=await (await fetch('/api/settings')).json(), k=cfg.keyboard||{};
  byId('keyboardEnabled').checked=!!k.enabled;
  for(const name of KEYBOARD_BUTTONS){byId('kb_'+name).value=(k.bindings?.[name]||[]).join('+');byId('kbmode_'+name).value=k.behavior?.[name]||'hold'}
  byId('keyboardState').textContent='Settings loaded. Enable output then save.';
 }catch(e){byId('keyboardState').textContent=e.message}
}
async function saveKeyboardBindings(){
 const bindings={};
 for(const name of KEYBOARD_BUTTONS){
  const raw=byId('kb_'+name).value.trim().toUpperCase();
  const keys=raw?raw.split('+').map(x=>x.trim()).filter(Boolean):[];
  if(keys.length>4||keys.some(key=>!KEYBOARD_KEY_RE.test(key))){byId('keyboardState').textContent='Invalid key name or too many keys in '+name+'. Use KEY_A or KEY_LEFTCTRL+KEY_C.';return}
  bindings[name]=keys;
 }
 try{
  const current=await (await fetch('/api/settings')).json();
  const behavior={};for(const name of KEYBOARD_BUTTONS)behavior[name]=byId('kbmode_'+name).value;
  current.keyboard={enabled:byId('keyboardEnabled').checked,bindings,behavior};
  const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(current)});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Save failed');
  byId('keyboardState').textContent='Saved. '+(current.keyboard.enabled?'Keyboard output enabled.':'Keyboard output disabled.');
 }catch(e){byId('keyboardState').textContent=e.message}
}
document.querySelectorAll('.nav').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.page==='mapping')loadKeyboardBindings()}));

async function refreshKeyboardStatus(){try{const d=await (await fetch('/api/keyboard/status',{cache:'no-store'})).json();const el=byId('keyboardState');if(el&&!el.textContent.startsWith('Saved')&&!el.textContent.startsWith('Invalid'))el.textContent=(d.enabled?'Enabled':'Disabled')+' · '+(d.available?'virtual keyboard ready':'waiting for first controller packet')+' · held keys: '+(d.active_keys||[]).join(', ')}catch(e){}}
setInterval(refreshKeyboardStatus,1500);

async function emergencyStopOutputs(){
 if(!confirm('Disable virtual mouse and keyboard output and release held inputs? The Bluetooth daemon will stay connected.'))return;
 const el=byId('actionResult');
 if(el)el.textContent='Stopping virtual outputs…';
 try{
  const r=await fetch('/api/output/emergency-stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  const d=await r.json();
  if(!r.ok)throw Error((d.errors||[]).join('; ')||d.error||'Emergency stop failed');
  if(el)el.textContent=d.message;
  if(byId('airStatus'))byId('airStatus').textContent='Disabled by emergency stop.';
  if(byId('keyboardState'))byId('keyboardState').textContent='Disabled and suspended by emergency stop. Re-enable in settings after releasing all controller buttons.';
 }catch(e){if(el)el.textContent='Emergency stop error: '+e.message}
}
async function releaseKeyboardNow(){
 try{
  const r=await fetch('/api/keyboard/release',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Emergency release failed');
  byId('keyboardState').textContent=d.message;
 }catch(e){byId('keyboardState').textContent=e.message}
}

function applyKeyboardPreset(combo){
 const target=prompt('Which controller button? trigger, click, home, back, vol_up, vol_down','trigger');
 if(!target||!KEYBOARD_BUTTONS.includes(target))return;
 byId('kb_'+target).value=combo;
 byId('keyboardState').textContent='Preset loaded into '+target+'. Press Save keyboard bindings to apply.';
}
function clearKeyboardBindings(){
 for(const name of KEYBOARD_BUTTONS)byId('kb_'+name).value='';
 byId('keyboardState').textContent='All fields cleared. Save keyboard bindings to apply.';
}

async function downloadDiagnosticBundle(){
 const status=byId('diagPlatform');if(status)status.textContent='Building diagnostic bundle…';
 try{
  const [diagnostics,stream,history]=await Promise.all([
   fetch('/api/diagnostics',{cache:'no-store'}).then(r=>r.json()),
   fetch('/api/upstream/telemetry',{cache:'no-store'}).then(r=>r.json()),
   fetch('/api/upstream/history',{cache:'no-store'}).then(r=>r.json())
  ]);
  const packets=(history.history||[]).slice(-120).map(item=>({
   at:item.at,buttons:item.telemetry?.buttons||{},touchpad:item.telemetry?.touchpad||null,
   samples:(item.telemetry?.samples||[]).slice(0,2)
  }));
  const bundle={format:'gearvr-diagnostic-bundle-v1',created_at:new Date().toISOString(),
   note:'Device address and Bluetooth identifiers are intentionally omitted.',
   diagnostics,stream:{state:stream.state,packet_count:stream.packet_count,packets_per_second:stream.packets_per_second,stream_age_seconds:stream.stream_age_seconds},
   recent_packets:packets};
  const blob=new Blob([JSON.stringify(bundle,null,2)],{type:'application/json'});
  const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;
  a.download='gearvr-diagnostics-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';
  document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
  if(status)status.textContent='Diagnostic bundle exported · '+packets.length+' recent packets · Bluetooth identifiers omitted.';
 }catch(e){if(status)status.textContent='Bundle export failed: '+e.message}
}

async function refreshSensorAnalysis(){
 try{
  const r=await fetch('/api/sensors/analysis',{cache:'no-store'}),d=await r.json();
  if(!r.ok)throw Error(d.error||'Sensor analysis unavailable');
  const put=(id,value)=>{const el=byId(id);if(el)el.textContent=value};
  put('analysisSamples',d.samples??0);
  put('analysisInterval',d.timing?.interval_ms==null?'—':d.timing.interval_ms+' ms');
  put('analysisJitter',d.timing?.jitter_ms==null?'—':d.timing.jitter_ms+' ms');
  put('analysisGaps',d.timing?.gaps??0);
  const stream=d.stream||{};
  const age=stream.last_packet_age_s;
  put('streamAge',age==null?'No packets':age.toFixed(1)+'s ago');
  put('streamRecent',stream.packets_last_10s??0);
  put('streamState',stream.state||'unknown');
  const health=byId('streamHealth');
  if(health){health.textContent=(stream.state||'unknown').toUpperCase();health.className='tag '+(stream.state==='live'?'green':stream.state==='stale'?'red':'')}
  const gh=d.gyro_health||{}, ga=gh.axes||{};
  put('gyroQuality',gh.quality||'insufficient data');
  const q=byId('gyroQuality');if(q)q.className='tag '+(gh.quality==='quiet'?'green':gh.quality==='noisy'?'red':'');
  put('gyroBiasMagnitude',gh.bias_magnitude_raw==null?'—':gh.bias_magnitude_raw.toFixed(1)+' raw');
  put('gyroBiasAxes',['x','y','z'].map(a=>ga[a]?.mean==null?'—':ga[a].mean.toFixed(1)).join(' / '));
  const noise=Object.values(ga).map(v=>Number(v.noise_sigma)).filter(Number.isFinite);
  put('gyroNoiseMax',noise.length?Math.max(...noise).toFixed(1)+' raw':'—');
  const lines=[];
  for(const [field,axes] of Object.entries(d.axes||{})){
   lines.push(field.replace('_raw','').toUpperCase());
   for(const [axis,v] of Object.entries(axes||{})){
    if(v)lines.push('  '+axis.toUpperCase()+': mean '+v.mean+' · σ '+v.stddev+' · min '+v.min+' · max '+v.max+' · n='+v.n);
   }
  }
  put('analysisAxes',lines.join('\n')||'Waiting for enough sensor packets…');
 }catch(e){const el=byId('analysisAxes');if(el)el.textContent='Analysis unavailable: '+e.message}
}
setInterval(()=>{if(byId('page-sensors')?.classList.contains('active'))refreshSensorAnalysis()},4000);


// Live controller activity radar: derives press edges from the shared daemon history.
let activityLastAt=0, activityLastButtons={}, activityEvents=[];
async function refreshInputActivity(){
 try{
  const r=await fetch('/api/upstream/history',{cache:'no-store'}),d=await r.json();
  const items=d.history||[], now=Date.now()/1000, cutoff=now-30;
  for(const item of items){
   const at=Number(item.at)||0;if(at<=activityLastAt)continue;
   activityLastAt=Math.max(activityLastAt,at);
   const buttons=item.telemetry?.buttons||{};
   for(const [name,pressed] of Object.entries(buttons)){
    const was=activityLastButtons[name];
    if(pressed===true&&was!==true)activityEvents.push({at,name});
    activityLastButtons[name]=pressed===true;
   }
  }
  activityEvents=activityEvents.filter(e=>e.at>=cutoff).slice(-300);
  const counts={};for(const e of activityEvents)counts[e.name]=(counts[e.name]||0)+1;
  const ranked=Object.entries(counts).sort((a,b)=>b[1]-a[1]);
  const held=Object.entries(activityLastButtons).filter(([,v])=>v).map(([k])=>k);
  const last=activityEvents[activityEvents.length-1];
  const put=(id,value)=>{const el=byId(id);if(el)el.textContent=value};
  put('activityPresses',activityEvents.length);
  put('activityTop',ranked[0]?.[0]?.replace(/_/g,' ')||'—');
  put('activityLast',last?Math.max(0,Math.round(now-last.at))+'s ago':'—');
  put('activityHeld',held.length);
  put('activityState',items.length?'Live history':'Waiting for packets');
  const el=byId('activityButtons');
  if(el)el.innerHTML=ranked.length?ranked.map(([name,n])=>'<div class="device"><b>'+name.replace(/_/g,' ')+'</b><span class="tag">'+n+' presses / 30s</span><span class="tiny">'+Math.round(n/Math.max(1,activityEvents.length)*100)+'%</span></div>').join(''):'<span class="tiny">No button presses in the last 30 seconds.</span>';
 }catch(e){putActivityError(e.message)}
}
function putActivityError(message){const el=byId('activityState');if(el)el.textContent='Unavailable: '+message}
setInterval(()=>{if(byId('page-sensors')?.classList.contains('active'))refreshInputActivity()},1000);
