import type {PerformanceReport,PerformanceHistory,TopicEvidence,QuestionEvidence} from './performance';
export type Comparison={size:number;rank:number|null;ties:number;percentile:number|null;median:number|null;upper_quarter:number|null;top_tenth:number|null;gap_above_median:number|null;membership_basis?:string};
export type ProfileHistory=PerformanceHistory&{comparison:Comparison;valid_accuracy:number|null;mapping_percentage:number|null;target_score:number|null;gap_to_target:number|null;total_questions:number};
export type LearningTopic=TopicEvidence&{teaching_status:'not_recorded'|'not_taught'|'taught'|'revised';importance:number;evidence_confidence:string;valid_accuracy:number|null;accuracy_interval:[number,number]|null;wrong_tests:number;retest_due:boolean;learning_status:string};
export type Reflection={reason:string;confidence:string;note:string};
export type ReviewQuestion=QuestionEvidence&{reflection:Reflection};
export type Priority={node_id:number;path:string;priority:number;reasons:string[];valid_accuracy:number|null};
export type RecoveryOutcome='wrong'|'blank'|'partial';
type RecoveryScenario={exam_id:number;exam_name:string;wrong:number;blank:number} & (
  {partial:number;gain_by_response:Record<RecoveryOutcome,number[]>} |
  {wrong_to_correct_gain:number;blank_to_correct_gain:number}
);
export type ProfileAnalytics={identity:{name:string;roll_no:string;class_name:string;section:string;session:string};subject_catalog:{id:number;name:string;code:string}[];goals:{target_percentage:number|null;subject_targets:Record<string,number>};valid_accuracy:number|null;mapping_percentage:number|null;unmapped_questions:number;reviewed_questions:number;
  trends:{exam_type:string;curriculum_id:number|null;total_questions:number;correct_marks:number|null;wrong_marks:number|null;marking_scheme?:PerformanceHistory['marking_scheme'];tests:number;recent_count:number;previous_count:number;recent_percentage:number|null;previous_percentage:number|null;change_points:number|null;range:[number,number];history:ProfileHistory[]}[];
  cohort:string;subject_benchmarks:(Comparison&{exam_id:number;exam_name:string;subject_id:number;subject_name:string;accuracy:number})[];
  revision_priorities:Priority[];linked_combinations:{concept_ids:number[];paths:string[];right:number;wrong:number;partial?:number;total:number}[];
  marks_recovery:RecoveryScenario[];explanation:string;tested_concepts:number;teaching_recorded:number};
export type ProfileData=Omit<PerformanceReport,'topics'|'history'>&{topics:LearningTopic[];history:ProfileHistory[];analytics:ProfileAnalytics};
export const reflectionReasons:Record<string,string>={not_reviewed:'Not reviewed',concept:'Concept understanding',recall:'Formula / factual recall',calculation:'Calculation',misread:'Misread question',linked_concepts:'Combining concepts',uncertain_attempt:'Uncertain attempt',bubble_marking:'Bubble marking',reported_time_shortage:'Reported time shortage',other:'Other'};
