import json
import unittest
from backend.app.modules.resources.analysis_schema import validate_answer, load_labels, AnalysisFailure

class LabelLimitTests(unittest.TestCase):
    def fixture(self):
        labels=load_labels()
        snapshot={**labels,'knowledge_points':['知识甲','知识乙','知识丙'],'max_labels_per_field':2}
        segment={'start_time':'00:00:00','end_time':'00:01:00','title':'主题','summary':'概括',
                 'knowledge_points':['知识甲'],'teaching_roles':[labels['teaching_roles'][0]],
                 'presentation_modes':[labels['presentation_modes'][0]]}
        return snapshot,{'status':'ok','warnings':[],'segments':[segment]}

    def test_each_label_field_rejects_more_than_two_without_truncating(self):
        for field in ['knowledge_points','teaching_roles','presentation_modes']:
            with self.subTest(field=field):
                snap,answer=self.fixture();answer['segments'][0][field]=snap[field][:3]
                with self.assertRaises(AnalysisFailure) as error:
                    validate_answer(json.dumps(answer,ensure_ascii=False),'v',60000,snap)
                self.assertIn('最多允许 2 项',error.exception.message)
                self.assertEqual(len(answer['segments'][0][field]),3)

    def test_zero_one_two_and_order_preserved(self):
        for count in [0,1,2]:
            snap,answer=self.fixture()
            for field in ['knowledge_points','teaching_roles','presentation_modes']:
                answer['segments'][0][field]=list(reversed(snap[field][:count]))
            normalized=validate_answer(json.dumps(answer,ensure_ascii=False),'v',60000,snap)
            for field in ['knowledge_points','teaching_roles','presentation_modes']:
                self.assertEqual(normalized['segments'][0][field],answer['segments'][0][field])

    def test_legacy_snapshot_keeps_original_limits(self):
        snap,answer=self.fixture();snap.pop('max_labels_per_field')
        answer['segments'][0]['knowledge_points']=snap['knowledge_points']
        normalized=validate_answer(json.dumps(answer,ensure_ascii=False),'v',60000,snap)
        self.assertEqual(len(normalized['segments'][0]['knowledge_points']),3)

    def test_whole_video_points_validate_and_preserve_order(self):
        snap,answer=self.fixture();snap['max_video_knowledge_points']=3
        with self.assertRaises(AnalysisFailure):validate_answer(json.dumps(answer),'v',60000,snap)
        for values in [[],['知识乙'],['知识丙','知识甲','知识乙']]:
            answer['video_knowledge_points']=values
            result=validate_answer(json.dumps(answer),'v',60000,snap)
            self.assertEqual(result['video_knowledge_points'],values)
        for values in [['知识甲']*2,['未知'],['知识甲','知识乙','知识丙','第四'], '知识甲']:
            answer['video_knowledge_points']=values
            with self.assertRaises(AnalysisFailure):validate_answer(json.dumps(answer),'v',60000,snap)
