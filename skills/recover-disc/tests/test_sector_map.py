import unittest

import fakes  # noqa: F401  (sets the import path)
from sector_map import (BAD, GOOD, RETRIED, SLOW, UNTRIED, block_end, begin_retry_round,
                        fill, longest_run, starting_sector, summarize)


class LongestRun(unittest.TestCase):
    def test_finds_the_longest(self):
        states = bytearray([UNTRIED, GOOD, UNTRIED, UNTRIED, BAD])
        self.assertEqual(longest_run(states, UNTRIED), (2, 4))

    def test_none_left(self):
        self.assertIsNone(longest_run(bytearray([GOOD, BAD]), UNTRIED))


class StartingSector(unittest.TestCase):
    def test_starts_at_the_edge_after_good_data(self):
        states = bytearray([GOOD] * 32 + [UNTRIED] * 320)
        self.assertEqual(starting_sector(states, (32, 352), 32), 32)

    def test_starts_at_the_beginning_of_the_disc(self):
        self.assertEqual(starting_sector(bytearray(320), (0, 320), 32), 0)

    def test_jumps_to_the_middle_after_trouble(self):
        for trouble in (BAD, SLOW, RETRIED):
            states = bytearray([trouble] * 32 + [UNTRIED] * 320)
            self.assertEqual(starting_sector(states, (32, 352), 32), 192)

    def test_never_aligns_to_before_the_run(self):
        states = bytearray([BAD] * 5 + [UNTRIED] * 4)
        self.assertEqual(starting_sector(states, (5, 9), 32), 5)


class Blocks(unittest.TestCase):
    def test_blocks_stay_aligned(self):
        self.assertEqual(block_end(20, 1000, 16), 32)

    def test_block_stops_at_the_end_of_the_run(self):
        self.assertEqual(block_end(32, 40, 16), 40)


class RetryRound(unittest.TestCase):
    def test_round_in_progress_is_left_alone(self):
        states = bytearray([BAD, RETRIED])
        begin_retry_round(states)
        self.assertEqual(states, bytearray([BAD, RETRIED]))

    def test_finished_round_starts_again(self):
        states = bytearray([GOOD, RETRIED, RETRIED])
        begin_retry_round(states)
        self.assertEqual(states, bytearray([GOOD, BAD, BAD]))


class Summary(unittest.TestCase):
    def test_counts(self):
        states = bytearray(10)
        fill(states, 0, 3, GOOD)
        fill(states, 3, 4, SLOW)
        fill(states, 4, 6, BAD)
        fill(states, 6, 7, RETRIED)
        s = summarize(states)
        self.assertEqual((s.total, s.read, s.failed, s.untried), (10, 4, 3, 3))


if __name__ == "__main__":
    unittest.main()
