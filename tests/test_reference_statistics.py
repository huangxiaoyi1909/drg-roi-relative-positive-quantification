import unittest

from tests.reference_statistics import classify, corrected_values


class ReferenceStatisticsTests(unittest.TestCase):
    def test_corrected_values_subtracts_one_background_mean_from_each_value(self):
        self.assertEqual(corrected_values([101, 125, 92], 12), [89, 113, 80])

    def test_classify_uses_unscaled_mad_and_strict_threshold(self):
        result = classify([1, 2, 2, 3, 20], 3)

        self.assertEqual(result.median, 2)
        self.assertEqual(result.mad, 1)
        self.assertEqual(result.threshold, 5)
        self.assertEqual(result.positive_flags, [False, False, False, False, True])

    def test_classify_does_not_mark_values_equal_to_threshold_as_positive(self):
        result = classify([1, 2, 3], 1)

        self.assertEqual(result.threshold, 3)
        self.assertEqual(result.positive_flags, [False, False, False])


if __name__ == "__main__":
    unittest.main()
