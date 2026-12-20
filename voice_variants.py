"""Add the audiobook voice selector to the generated player."""
def apply_variant_ui(html):
    if 'id="voiceVariant"' in html:
        return html
    html = html.replace(
        '<footer><select aria-label="Скорость"',
        '<div style="display:flex;align-items:center;justify-content:center;gap:12px;margin:12px 0">'
        '<label for="voiceVariant">Озвучка</label>'
        '<select id="voiceVariant" style="border:1px solid var(--line);border-radius:10px;padding:8px 12px">'
        '<option value="old">Старая</option><option value="film">film</option></select></div>'
        '\n<footer><select aria-label="Скорость" ', 1)
    html = html.replace('function file(j){', """let preferredVoice='old'
try{preferredVoice=localStorage.getItem('audio-voice:'+book)||'old'}catch{}
const variantCache=window.caches?await caches.open('film-catalog-v1').catch(()=>null):null
let variantsResponse=await fetch('/audio-variants',{cache:'no-store'}).catch(()=>null)
if(variantsResponse?.ok&&variantCache)await variantCache.put('/audio-variants',variantsResponse.clone()).catch(()=>{})
if(!variantsResponse?.ok&&variantCache)variantsResponse=await variantCache.match('/audio-variants').catch(()=>null)
const filmVariants=variantsResponse?.ok?await variantsResponse.json():{}
const usesFilm=j=>book==='king'&&preferredVoice==='film'&&!!filmVariants[numbers[j]]
function file(j){
 if(usesFilm(j))return '/film/'+numbers[j]+'.mp3'
""", 1)
    lines = html.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith('const sizes='))
    lines[index] = lines[index].replace('const sizes=', 'const originalSizes=', 1)
    lines.insert(index + 1, "const sizes=new Proxy(originalSizes,{get(target,key){const j=typeof key==='string'?Number(key):NaN;return Number.isInteger(j)&&usesFilm(j)?filmVariants[numbers[j]].size:Reflect.get(target,key)}})")
    html = '\n'.join(lines) + '\n'
    html = html.replace('function load(j,run){', """$('voiceVariant').onchange=()=>{
 if(saving){$('voiceVariant').value=usesFilm(i)?'film':'old';return}
 const run=!a.paused
 const position=Number(s.value)
 ready=false
 a.pause()
 if(data[i]!==-1)remember(position)
 preferredVoice=$('voiceVariant').value
 try{localStorage.setItem('audio-voice:'+book,preferredVoice)}catch{}
 updateChapterList()
 load(i,false)
 manual=true
 if(run)start()
}
function load(j,run){""", 1)
    html = html.replace(
        'refreshText();row(old);row(i);if(run)',
        """$('voiceVariant').options[1].disabled=book!=='king'||!filmVariants[numbers[i]]
 $('voiceVariant').value=usesFilm(i)?'film':'old'
 refreshText();row(old);row(i);if(run)""", 1)
    return html
