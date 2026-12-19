import copy,unittest
from ndua import extras


class ListeningContext(unittest.TestCase):
    def test_window_and_note_order_and_scope(self):
        events=[dict(stage='write',tool='stem',turn=i,observed=dict(source=('bass','other')[i%2],
                window=[i,i+1]),summary=f'after {i-1}') for i in range(10)]
        job=dict(stage='write',history=events)
        original=copy.deepcopy(job)
        result=extras.listening_context(job)
        self.assertEqual(len(result),6)
        self.assertEqual(result[-1],dict(heard='bass',window=[8,9],note='after 8',turn=9))
        self.assertEqual(job,original)
        self.assertEqual(extras.listening_context(dict(job,stage='review')),[])
        self.assertEqual(extras.listening_context(dict(job,stage='critique')),[])
        for event in (dict(tool='write',stage='write'),dict(events[8],stale=True),
                      dict(events[8],observed={'error':'no data'})):
            self.assertEqual(extras.listening_context(dict(job,history=events[:8]+[event,events[-1]])),[])

    def test_no_payload_without_pending_tool(self):
        result=extras.prepare(None,dict(stage='write',history=[]),'x',{},[],None)
        self.assertNotIn('recentStemNotes',result[2])
