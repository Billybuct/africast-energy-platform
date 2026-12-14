import unittest
from unittest.mock import Mock
import numpy as np
from stable_dispatch import stable_solve

class StabilityTests(unittest.TestCase):
 def test_retries_limited_solution_and_keeps_lower_objective(self):
  solver=Mock(side_effect=[{'feasible':True,'objective_usd':100,'mip_gap':.08},{'feasible':True,'objective_usd':95,'mip_gap':.01}])
  r=stable_solve(None,None,None,None,None,solver=solver)
  self.assertEqual(r['objective_usd'],95);self.assertEqual(r['quality'],'converged');self.assertEqual(len(r['attempts']),2)
 def test_retry_cannot_replace_better_feasible_incumbent(self):
  solver=Mock(side_effect=[{'feasible':True,'objective_usd':100,'mip_gap':.08},{'feasible':True,'objective_usd':110,'mip_gap':.01}])
  r=stable_solve(None,None,None,None,None,solver=solver)
  self.assertEqual(r['objective_usd'],100);self.assertEqual(r['quality'],'limited')
 def test_infeasible_and_nonfinite_results_not_accepted(self):
  solver=Mock(side_effect=[{'feasible':False},{'feasible':True,'objective_usd':np.nan,'mip_gap':np.nan}])
  self.assertFalse(stable_solve(None,None,None,None,None,solver=solver)['feasible'])
 def test_converged_result_needs_no_retry(self):
  solver=Mock(return_value={'feasible':True,'objective_usd':100,'mip_gap':.015})
  self.assertEqual(stable_solve(None,None,None,None,None,solver=solver)['quality'],'converged')
  self.assertEqual(solver.call_count,1)
if __name__=='__main__':unittest.main()
