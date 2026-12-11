import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.agent_gate import check


def valid():
    return {
        "contract": {"goal": "g", "in_scope": ["i"], "out_scope": ["o"],
                     "acceptance": ["a"], "definition_of_done": "d"},
        "analyses": [{"id": "a1", "source": "s"}, {"id": "a2", "source": "s"},
                     {"id": "a3", "source": "s"}],
        "review": {"status": "passed", "blocking": 0},
        "tests": ["python3.11 -B -m unittest discover"],
        "commit_allowed": True,
    }


class AgentGateTests(unittest.TestCase):
    def check(self, value):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "task.json"
            path.write_text(json.dumps(value))
            return check(path)

    def test_accepts_complete_state(self):
        self.assertEqual(self.check(valid()), [])

    def test_rejects_missing_analyses_review_or_tests(self):
        for mutate in (lambda value: value.update(analyses=[]),
                       lambda value: value.update(review={"status": "pending"}),
                       lambda value: value.update(tests=[]),
                       lambda value: value.update(commit_allowed=False)):
            value = valid()
            mutate(value)
            with self.subTest(value=value):
                self.assertTrue(self.check(value))


if __name__ == "__main__":
    unittest.main()
