"""Small, deterministic teaching runner shared by browser execution and tests."""
import ast
import builtins
import contextlib
import io
import json
import sys
import time
import traceback

class LessonLimit(Exception):
    pass

class LimitedOutput(io.StringIO):
    def write(self, value):
        if self.tell() + len(value) > 12000:
            raise LessonLimit('The output is too long. Check whether your loop ever stops.')
        return super().write(value)

def revision_execute(payload):
    code = payload.get('code', '')
    checks = payload.get('tests', [{'inputs': payload.get('inputs', [])}])
    if not isinstance(code, str) or len(code) > 18000:
        return {'error': 'Keep your program below 18,000 characters.'}
    try:
        tree = ast.parse(code, filename='<your code>')
        # Parsing alone accepts some invalid contexts (for example, a top-level
        # break or return). Compile here so those errors receive the same
        # learner-facing line number and message as other syntax errors.
        compiled = compile(tree, '<your code>', 'exec')
    except SyntaxError as error:
        return {'error': error.msg, 'kind': type(error).__name__, 'line': error.lineno, 'output': ''}
    if any(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(tree)):
        return {'error': 'This Year 9 lab uses core Python. Remove import lines and use input, print, variables, comparisons and loops.', 'kind': 'LessonLimit', 'output': ''}
    present = {type(node).__name__ for node in ast.walk(tree)}
    present.update(node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name))
    missing = [item for item in payload.get('requirements', []) if item not in present]
    results = []
    for test in checks[:12]:
        output = LimitedOutput()
        inputs = iter([str(x) for x in test.get('inputs', [])])
        input_count = 0
        def lesson_input(prompt=''):
            nonlocal input_count
            input_count += 1
            if prompt and not payload.get('checking'):
                output.write(str(prompt))
            try:
                return next(inputs)
            except StopIteration:
                raise EOFError('Your program asked for another input. Add one input value per line in the Inputs box.') from None
        def lesson_range(*args):
            result = range(*args)
            if len(result) > 10000:
                raise LessonLimit('Use at most 10,000 repetitions in this practice lab.')
            return result
        allowed = {name: getattr(builtins, name) for name in ('print', 'int', 'float', 'str', 'bool', 'len', 'abs', 'min', 'max', 'round', 'sum', 'enumerate', 'list', 'tuple', 'range')}
        allowed.update(input=lesson_input, range=lesson_range)
        namespace = {'__builtins__': allowed, '__name__': '__main__'}
        steps, started = 0, time.monotonic()
        def trace(frame, event, arg):
            nonlocal steps
            if frame.f_code.co_filename == '<your code>' and event == 'line':
                steps += 1
                if steps > 20000 or time.monotonic() - started > 2:
                    raise LessonLimit('This loop ran for too long. Check its condition and update the counter inside the loop.')
            return trace
        error = None
        try:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                sys.settrace(trace)
                exec(compiled, namespace, namespace)
        except BaseException as exc:
            frames = traceback.extract_tb(exc.__traceback__)
            line = next((frame.lineno for frame in reversed(frames) if frame.filename == '<your code>'), None)
            error = {'error': str(exc), 'kind': type(exc).__name__, 'line': line}
        finally:
            sys.settrace(None)
        result = {'output': output.getvalue().rstrip(), 'inputs': test.get('inputs', []), 'inputCount': input_count}
        if error:
            result.update(error)
        if 'expected' in test:
            result['expected'] = str(test['expected']).rstrip()
            result['passed'] = not error and result['output'] == result['expected']
        results.append(result)
        if error:
            break
    return {'results': results, 'missing': missing, 'passed': bool(results) and not missing and all(row.get('passed', not row.get('error')) for row in results) and len(results) == min(len(checks), 12)}

def revision_run_json(payload_json):
    return json.dumps(revision_execute(json.loads(payload_json)))
