import math
import unittest

from scripts.simulate_custom_irm import days_to_liquidation, hf_after_days, irm_rate


class TestMathInvariants(unittest.TestCase):
    def test_irm_rate_reference_point(self):
        utilization = 0.980628279249048
        rate = irm_rate(utilization=utilization, s1=0.035, s2=0.40, u_opt=0.87, base_rate=0.0)
        self.assertTrue(math.isclose(rate, 0.3753947053816863, rel_tol=1e-12, abs_tol=1e-12))

    def test_days_to_liquidation_reference_largest_address_current_apr(self):
        hf0 = 1.0124509320377555
        usdc_share = 0.8445170580210767
        usdc_apr = 0.116800468476821
        other_apr = 0.07501659684262761
        ttl = days_to_liquidation(hf0=hf0, usdc_share=usdc_share, usdc_apr=usdc_apr, other_apr=other_apr)
        self.assertTrue(math.isclose(ttl, 43.19958759777777, rel_tol=1e-9, abs_tol=1e-9))

    def test_higher_apr_reduces_time_to_liquidation(self):
        hf0 = 1.0124509320377555
        usdc_share = 0.8445170580210767
        other_apr = 0.07501659684262761
        ttl_low = days_to_liquidation(hf0=hf0, usdc_share=usdc_share, usdc_apr=0.20, other_apr=other_apr)
        ttl_high = days_to_liquidation(hf0=hf0, usdc_share=usdc_share, usdc_apr=0.40, other_apr=other_apr)
        self.assertLess(ttl_high, ttl_low)

    def test_hf_after_days_monotonic(self):
        hf0 = 1.05
        usdc_share = 0.9
        usdc_apr = 0.30
        other_apr = 0.08
        hf_7d = hf_after_days(hf0, usdc_share, usdc_apr, other_apr, 7)
        hf_30d = hf_after_days(hf0, usdc_share, usdc_apr, other_apr, 30)
        self.assertLess(hf_30d, hf_7d)


if __name__ == "__main__":
    unittest.main()
