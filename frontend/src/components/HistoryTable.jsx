import { API_BASE } from '../services/api';

export default function HistoryTable({ items, onDelete }) {
  return <div className='overflow-x-auto rounded-2xl glass'><table className='w-full text-sm'><thead><tr className='text-left text-slate-300'><th className='p-3'>Date</th><th>Text</th><th>Lang</th><th>Audio</th><th></th></tr></thead><tbody>{items.map(i => <tr key={i.id} className='border-t border-white/10'><td className='p-3'>{new Date(i.date).toLocaleString()}</td><td className='max-w-md truncate'>{i.text}</td><td>{i.language}</td><td><audio controls preload='metadata' src={`${API_BASE}${i.audio_url}`} /></td><td><a href={`${API_BASE}${i.audio_url}`} className='text-blue-300'>Download</a><button onClick={() => onDelete(i.id)} className='ml-3 text-red-300'>Delete</button></td></tr>)}</tbody></table></div>;
}
