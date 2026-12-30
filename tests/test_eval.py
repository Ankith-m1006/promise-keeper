"""Accuracy of find_promises on tests/data/promises_eval.json (short GitHub-style comments).

A comment counts as caught if find_promises returns at least one promise for it.
Precision = caught real promises / everything caught. Recall = caught real promises / all real promises.
For each real promise caught, the what, due_words and due are checked too.
"""
import json
import os
import unittest

from pk.extract import find_promises

DATA = os.path.join(os.path.dirname(__file__), "data", "promises_eval.json")


def load():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def run():
    data = load()
    tp, fp, fn, wrong = 0, [], [], []
    for i, item in enumerate(data["items"]):
        mine = item.get("mine", True)
        msg = {"id": f"e{i}", "source": "github", "date": data["sent"], "subject": "", "text": item["text"],
               "mine": mine, "from": item.get("from", "Ankith-m1006" if mine else "someone"),
               "to": "someone" if mine else "Ankith-m1006", "link": ""}
        got = find_promises(msg)
        if item["promise"] and got:
            tp += 1
            p = got[0]
            problems = []
            if item["what"].lower() not in p["what"].lower():
                problems.append(f"what={p['what']!r} want {item['what']!r}")
            if (item["due_words"] or "").lower() != (p["due_words"] or "").lower():
                problems.append(f"due_words={p['due_words']!r} want {item['due_words']!r}")
            if p["due"] != item["due"]:
                problems.append(f"due={p['due']!r} want {item['due']!r}")
            if problems:
                wrong.append((item["text"], problems))
        elif item["promise"]:
            fn.append(item["text"])
        elif got:
            fp.append((item["text"], [p["what"] for p in got]))
    precision = tp / (tp + len(fp)) if tp + len(fp) else 0.0
    recall = tp / (tp + len(fn)) if tp + len(fn) else 0.0
    return precision, recall, fp, fn, wrong


class Eval(unittest.TestCase):
    def test_set_is_big_and_balanced(self):
        items = load()["items"]
        yes = sum(1 for x in items if x["promise"])
        self.assertGreaterEqual(len(items), 80)
        self.assertGreaterEqual(yes, 35)
        self.assertGreaterEqual(len(items) - yes, 35)

    def test_precision_and_recall(self):
        precision, recall, fp, fn, wrong = run()
        print(f"\npromise eval: precision {precision:.3f}, recall {recall:.3f}")
        for text, what in fp:
            print(f"  false promise: {text!r} -> {what}")
        for text in fn:
            print(f"  missed promise: {text!r}")
        for text, problems in wrong:
            print(f"  wrong fields: {text!r}: {'; '.join(problems)}")
        self.assertGreaterEqual(precision, 0.9)
        self.assertGreaterEqual(recall, 0.85)

    def test_fields_of_caught_promises(self):
        _, _, _, _, wrong = run()
        self.assertEqual(wrong, [], "caught promises with the wrong what/due_words/due")


if __name__ == "__main__":
    unittest.main()
