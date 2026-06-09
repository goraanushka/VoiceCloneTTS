import { useState } from 'react';
import Navbar from './components/Navbar';
import Sidebar from './components/Sidebar';
import { API_BASE, api } from './services/api';

function Message({ text }) { return text && <p className='mt-3 p-3 rounded-xl bg-slate-900 text-blue-200'>{text}</p>; }
const MAX_REFERENCE_TEXT_CHARS = 500;

function Pipeline() {
  const [file, setFile] = useState(null), [consent, setConsent] = useState(false), [profileId, setProfileId] = useState(''), [referenceText, setReferenceText] = useState(''), [generationText, setGenerationText] = useState(''), [qualityMode, setQualityMode] = useState('balanced'), [speechSpeed, setSpeechSpeed] = useState(0.88), [message, setMessage] = useState(''), [creatingProfile, setCreatingProfile] = useState(false), [uploading, setUploading] = useState(false), [generating, setGenerating] = useState(false), [audioUrl, setAudioUrl] = useState(''), [audioDebug, setAudioDebug] = useState('');
  async function request(call) {
    try {
      const { data } = await call();
      if (data.profile_id) setProfileId(data.profile_id);
      if (data.success === true && data.audio_url) {
        const fullAudioUrl = data.audio_url.startsWith('http') ? data.audio_url : `${API_BASE}${data.audio_url}`;
        const cacheBustedUrl = `${fullAudioUrl}?t=${Date.now()}`;
        setAudioUrl(cacheBustedUrl);
        setAudioDebug(`audio_url=${data.audio_url} | full=${cacheBustedUrl} | duration=${data.duration ?? 'unknown'}s | size=${data.size_bytes ?? 'unknown'} bytes | speed=${data.speed ?? 'unknown'}`);
      }
      if (data.message === 'Speech generated locally with F5-TTS.' && (!data.success || !data.audio_url)) {
        setMessage('Speech generation finished, but no playable audio URL was returned.');
        return data;
      }
      setMessage(data.warning || data.message || JSON.stringify(data));
      return data;
    } catch (e) {
      setMessage(e.response?.data?.detail || e.message);
      return null;
    }
  }
  async function upload() {
    if (!file) return setMessage('Choose an audio file first.');
    if (!referenceText.trim()) return setMessage('Reference transcript is required because auto-transcription is disabled.');
    const body = new FormData(); body.append('file', file); body.append('consent_confirmed', String(consent)); body.append('reference_text', referenceText.trim());
    setUploading(true);
    try { await request(() => api.post('/upload-voice', body)); } finally { setUploading(false); }
  }
  async function generate() {
    const textToSynthesize = generationText.trim();
    const transcript = referenceText.trim();
    if (!textToSynthesize) return setMessage('Text is required.');
    if (!transcript) return setMessage('Reference transcript is required because auto-transcription is disabled.');
    if (transcript.length > MAX_REFERENCE_TEXT_CHARS) return setMessage('Reference transcript is too long for F5-TTS. Use only 1-3 sentences matching the reference voice clip.');
    const payload = {
      profile_id: profileId || null,
      text: textToSynthesize,
      language: 'en',
      reference_text: transcript,
      quality_mode: qualityMode,
      speed: speechSpeed,
    };
    setGenerating(true);
    setMessage('CPU mode is enabled for Intel Iris Xe systems. Generation can take a few minutes.');
    try { return await request(() => api.post('/generate-speech', payload)); } finally { setGenerating(false); }
  }
  return <div className='space-y-5'>
    <div className='p-6 rounded-3xl glass space-y-3'>
      <h2 className='text-2xl font-bold'>1. Upload reference voice</h2>
      <p>Use clean 2-minute single-speaker audio. The app will select the best 10-15 second reference segment.</p>
      <label className='block'><input type='checkbox' checked={consent} onChange={e => setConsent(e.target.checked)} className='mr-2' />I own this voice or have explicit permission to use it.</label>
      <label className='block font-semibold'>Reference transcript - paste 1-3 lines matching your uploaded voice</label>
      <textarea className='w-full h-24 bg-slate-950/60 p-3 rounded-xl' value={referenceText} onChange={e => setReferenceText(e.target.value)} placeholder='Use only 1-3 sentences matching the reference voice clip, not the text you want to generate.' />
      <input type='file' accept='.wav,.mp3,.m4a,.flac,.ogg' onChange={e => setFile(e.target.files[0])} />
      <button disabled={!file || !consent || uploading} onClick={upload} className='px-4 py-2 bg-blue-500 rounded-xl disabled:opacity-50'>{uploading ? 'Uploading and preparing...' : 'Upload reference'}</button>
    </div>
    <div className='p-6 rounded-3xl glass space-y-3'>
      <h2 className='text-2xl font-bold'>2. Prepare and validate reference</h2>
      <p>The backend converts to mono 24 kHz WAV, normalizes volume, removes long silence, and selects the cleanest short reference segment for F5-TTS.</p>
      <div className='space-x-3'><button disabled={!profileId} onClick={() => request(() => api.post('/prepare-dataset', { profile_id: profileId }))} className='px-4 py-2 bg-blue-500 rounded-xl disabled:opacity-50'>Prepare reference</button><button disabled={!profileId} onClick={() => request(() => api.post('/validate-dataset', { profile_id: profileId }))} className='px-4 py-2 bg-blue-500 rounded-xl disabled:opacity-50'>Validate reference</button></div>
    </div>
    <div className='p-6 rounded-3xl glass space-y-3'>
      <h2 className='text-2xl font-bold'>3. Create local voice profile</h2>
      <p>F5-TTS uses the prepared reference audio directly for local zero-shot voice cloning. This does not call any hosted speech API.</p>
      <button disabled={!profileId || creatingProfile} onClick={async () => { setCreatingProfile(true); try { await request(() => api.post('/train', { profile_id: profileId })); } finally { setCreatingProfile(false); } }} className='px-4 py-2 bg-blue-500 rounded-xl disabled:opacity-50'>{creatingProfile ? 'Creating profile...' : 'Create local voice profile'}</button>
    </div>
    <div className='p-6 rounded-3xl glass space-y-3'>
      <h2 className='text-2xl font-bold'>4. Synthesize locally</h2>
      <p className='text-amber-200'>CPU mode is enabled for Intel Iris Xe systems. Generation can take a few minutes.</p>
      <label className='block font-semibold'>Text to speak - write anything you want the cloned voice to say</label>
      <textarea className='w-full h-24 bg-slate-950/60 p-3 rounded-xl' value={generationText} onChange={e => setGenerationText(e.target.value)} placeholder='Write the new text for the cloned voice. Longer text is split into chunks automatically by the backend.' />
      <label className='block font-semibold'>Quality mode</label>
      <select className='bg-slate-950/60 p-3 rounded-xl' value={qualityMode} onChange={e => setQualityMode(e.target.value)}>
        <option value='fast'>Fast</option>
        <option value='balanced'>Balanced</option>
        <option value='quality'>Quality</option>
        <option value='ultra'>Ultra</option>
      </select>
      <label className='block font-semibold'>Speech pace</label>
      <select className='bg-slate-950/60 p-3 rounded-xl' value={speechSpeed} onChange={e => setSpeechSpeed(Number(e.target.value))}>
        <option value={0.82}>Slow</option>
        <option value={0.88}>Natural</option>
        <option value={0.98}>Fast</option>
      </select>
      <p className='text-sm text-slate-300'>If voice sounds too fast, choose Slow or Natural pace. Balanced + Natural is recommended for CPU.</p>
      <button disabled={!profileId || !generationText.trim() || generating} onClick={generate} className='px-4 py-2 bg-blue-500 rounded-xl disabled:opacity-50'>{generating ? 'Generating on CPU...' : 'Synthesize with F5-TTS'}</button>
      {audioUrl && <audio className='w-full' controls preload='metadata' src={audioUrl} />}
      {audioDebug && <p className='text-xs text-slate-400 break-all'>{audioDebug}</p>}
      <Message text={message} />
    </div>
  </div>;
}

export default function App() { const [page, setPage] = useState('Home'); return <><Navbar /><div className='md:flex'><Sidebar page={page} setPage={setPage} /><main className='flex-1 p-6'>{page === 'Home' ? <div className='p-8 rounded-3xl glass'><h1 className='text-4xl font-bold mb-3'>Local F5-TTS Voice Cloning</h1><p>Upload a consented reference sample, prepare it locally, then synthesize speech with F5-TTS on your own machine.</p></div> : page === 'Generate' ? <Pipeline /> : <div className='p-8 rounded-3xl glass'>Generated history appears after local synthesis.</div>}</main></div><footer className='p-6 text-center text-slate-400'>Local F5-TTS reference cloning</footer></>; }
