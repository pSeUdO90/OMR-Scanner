import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,type Exam} from '../api';
import PageTitle from '../components/PageTitle';
import MappingReadiness from '../components/MappingReadiness';
import QuestionConceptMapping from '../components/QuestionConceptMapping';

export default function SyllabusMapping(){
  const [exams,setExams]=useState<Exam[]>([]),[examId,setExamId]=useState(0),[error,setError]=useState('');
  useEffect(()=>{let cancelled=false;api.get<Exam[]>('/api/exams').then(rows=>{if(!cancelled)setExams(rows);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[]);
  const exam=exams.find(e=>e.id===examId);
  return <><PageTitle icon="subjects" subtitle="Assign syllabus concepts to exam questions; library editing is kept separate.">Syllabus mapping</PageTitle>
    <p><Link to="/syllabus">Open syllabus library</Link></p>{error&&<p className="error">{error}</p>}
    <div className="card"><label>Exam to map<select value={examId} onChange={e=>setExamId(Number(e.target.value))}><option value={0}>Choose an exam</option>{exams.map(e=><option key={e.id} value={e.id}>{e.name} · {e.exam_date}</option>)}</select></label></div>
    {exam?<QuestionConceptMapping key={exam.id} exam={exam}/>:<MappingReadiness/>}
  </>;
}
