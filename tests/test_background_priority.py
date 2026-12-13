"""The download thread runs at background priority, and so does every FFmpeg it starts."""

import os
import subprocess
import threading
import unittest

import background_priority as bp


def nice_of(tid):
    return os.getpriority(os.PRIO_PROCESS, tid)


@unittest.skipUnless(hasattr(os, 'setpriority'), 'needs setpriority')
class LowerThisThread(unittest.TestCase):
    def run_in_thread(self, fn):
        out = {}
        t = threading.Thread(target=lambda: out.setdefault('v', fn()))
        t.start()
        t.join()
        return out['v']

    def test_thread_and_its_children_are_lowered_and_the_caller_is_not(self):
        before = nice_of(threading.get_native_id())

        def work():
            bp.lower_this_thread()
            child = subprocess.run(['sh', '-c', 'cut -d" " -f19 /proc/self/stat'],
                                   capture_output=True, text=True, check=True)
            return nice_of(threading.get_native_id()), int(child.stdout)

        mine, childs = self.run_in_thread(work)
        self.assertGreaterEqual(mine, bp.NICE)
        self.assertGreaterEqual(childs, bp.NICE)
        self.assertEqual(nice_of(threading.get_native_id()), before)

    def test_a_thread_already_lower_stays_lower(self):
        def work():
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
            bp.lower_this_thread()
            return nice_of(threading.get_native_id())

        self.assertEqual(self.run_in_thread(work), 15)

    def test_off_switch(self):
        os.environ['AVMS_LOW_PRIORITY'] = '0'
        try:
            def work():
                start = nice_of(threading.get_native_id())
                bp.lower_this_thread()
                return start, nice_of(threading.get_native_id())

            start, after = self.run_in_thread(work)
            self.assertEqual(start, after)
        finally:
            del os.environ['AVMS_LOW_PRIORITY']


if __name__ == '__main__':
    unittest.main()
