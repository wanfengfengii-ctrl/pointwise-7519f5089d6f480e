"""Run this project's full unittest suite and the retune HTTP scenarios."""
import subprocess
import sys
import unittest


def main():
    suite = unittest.defaultTestLoader.discover('tests', top_level_dir='.')
    if suite.countTestCases():
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    else:
        print('No tests discovered in tests/', file=sys.stderr)
        result = unittest.TestResult()
    for status, failed_cases in (
        ('FAIL', (test for test, _ in result.failures)),
        ('ERROR', (test for test, _ in result.errors)),
        ('UNEXPECTED_SUCCESS', result.unexpectedSuccesses),
    ):
        for test in failed_cases:
            print(f'{status} {test.id()}')
    successful = result.testsRun > 0 and result.wasSuccessful()
    print(f'TEST SUMMARY total={result.testsRun} failures={len(result.failures)} '
          f'errors={len(result.errors)} skipped={len(result.skipped)} '
          f'expected_failures={len(result.expectedFailures)} '
          f'unexpected_successes={len(result.unexpectedSuccesses)} '
          f'result={"PASS" if successful else "FAIL"}')
    if not successful:
        return 1
    print('RETUNE SCENARIOS python3 -B retune_cases.py')
    scenario = subprocess.run([sys.executable, '-B', 'retune_cases.py'])
    if scenario.returncode != 0:
        print('RETUNE SCENARIOS result=FAIL')
        return scenario.returncode
    print('RETUNE SCENARIOS result=PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
