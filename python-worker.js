'use strict';
let python;
let initialization;
async function initialise() {
  if (!initialization) initialization = (async () => {
    self.postMessage({type:'loading'});
    importScripts('https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js');
    python = await loadPyodide({indexURL:'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/'});
    const response = await fetch('python-runner.py');
    if (!response.ok) throw new Error('The teaching runner could not load. Refresh the page and try again.');
    await python.runPythonAsync(await response.text());
    self.postMessage({type:'ready'});
  })();
  return initialization;
}
self.onmessage = async ({data}) => {
  try {
    await initialise();
    if (data.type === 'init') return;
    self.postMessage({type:'running',id:data.id});
    const runner = python.globals.get('revision_run_json');
    try {
      const result = JSON.parse(runner(JSON.stringify(data.payload)));
      self.postMessage({type:'result',id:data.id,result});
    } finally { runner.destroy(); }
  } catch (error) {
    self.postMessage({type:'failure',id:data.id,message:String(error)});
  }
};
