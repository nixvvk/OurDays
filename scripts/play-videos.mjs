// Opens the album in headless Chrome and plays every video of it, as a person does: event, picture, play.
// For scripts/check-videos.py. Arguments: the address, a folder for the browser. Prints one line of JSON.
import { spawn } from 'node:child_process'

const [address, folder] = process.argv.slice(2)
const chrome = spawn(process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + folder, '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--mute-audio', '--autoplay-policy=no-user-gesture-required', 'about:blank'],
  { stdio: ['ignore', 'ignore', 'pipe'] })
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))
const limit = setTimeout(() => { chrome.kill(); console.error('The browser did not finish.'); process.exit(1) }, 90000)
try {
  const debug = await new Promise(resolve => {
    let text = ''
    chrome.stderr.on('data', data => { text += data; const found = text.match(/ws:\/\/([^/]+)\S+/); if (found) resolve(found[1]) })
  })
  const tab = await (await fetch(`http://${debug}/json/new?about:blank`, { method: 'PUT' })).json()
  const socket = new WebSocket(tab.webSocketDebuggerUrl)
  await new Promise(resolve => { socket.onopen = resolve })
  let number = 0
  const waiting = new Map(), errors = []
  socket.onmessage = event => {
    const message = JSON.parse(event.data)
    if (message.id) return waiting.get(message.id)(message.result)
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.exception?.description)
  }
  const send = (method, params = {}) => new Promise(resolve => { waiting.set(++number, resolve); socket.send(JSON.stringify({ id: number, method, params })) })
  const page = async code => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', { expression: code, awaitPromise: true, returnByValue: true })
    if (exceptionDetails) throw Error(exceptionDetails.exception?.description)
    return result.value
  }
  await send('Runtime.enable')
  await send('Page.enable')
  await send('Page.navigate', { url: address })
  for (let i = 0; i < 100 && !await page("typeof openEvent==='function'&&!!document.querySelector('.event-card')"); i++) await sleep(100)
  const played = await page(`(async()=>{
    const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)),found={};
    const {years}=await (await fetch('/api/library')).json();
    for(const {year} of years)for(const {id} of (await (await fetch('/api/library/year/'+year)).json()).events){
      await openEvent(id);
      for(const item of state.current.photos.filter(photo=>photo.media==='video')){
        openLight(item.id,[item]);
        const video=document.querySelector('#light-video');
        await video.play();
        for(let i=0;i<50&&video.currentTime<1;i++)await wait(100);
        found[item.id]={at:video.currentTime,width:video.videoWidth,height:video.videoHeight,seconds:video.duration};
        document.querySelector('.light-close').click();
      }
      closeEvent();
    }
    return found})()`)
  console.log(JSON.stringify({ played, errors }))
} finally {
  clearTimeout(limit)
  chrome.kill()
}
process.exit(0)
