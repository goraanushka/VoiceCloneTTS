import {API_BASE} from '../services/api';
export default function AudioPlayer({src}){if(!src)return null;let url=src.startsWith('http')?src:API_BASE+'/'+src;return <div className='mt-4 p-4 rounded-2xl glass'><audio controls src={url} className='w-full'/><a className='inline-block mt-3 px-4 py-2 bg-violet-500 rounded-xl' href={url} download>Download Audio</a></div>}
