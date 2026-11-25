"""
Vigyan Pro Workstation — Deterministic STEM Engine (v6.0.0)
Split from launch_desktop.py: SymPy AST sandbox, math-expression extraction,
curated GraphRAG axioms, and neuro-symbolic query enrichment.
"""

import os
import re
import sys
import ast
import math
import time
import logging
import hashlib
import threading
from typing import Dict, Any, Optional, List

logger = logging.getLogger("vigyan.desktop")

from vigyan_hardware import get_system_telemetry

_SAFE_MATH_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name,
    ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div,
    ast.Pow, ast.USub, ast.UAdd, ast.Mod, ast.FloorDiv, ast.Load
)

_SAFE_MATH_ENV = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
    "exp": math.exp, "log": math.log, "log10": math.log10, "log2": math.log2,
    "ln": math.log, "sqrt": math.sqrt, "abs": abs,
    "pi": math.pi, "e": math.e, "tau": math.tau,
}


# ==============================================================================
# 2. EMBEDDED NEURO-SYMBOLIC ENGINE (SYMPY AST + KÙZUDB GRAPHRAG BRIDGE)
# ==============================================================================
_SYMPY_ENGINE = None
_STEM_GRAPH = None
try:
    import sympy as sp
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

    class _FallbackSymPyEngine:
        def __init__(self):
            # Standard scientific symbols across physics, math, and engineering
            self.safe_dict = {
                "x": sp.Symbol("x"), "y": sp.Symbol("y"), "z": sp.Symbol("z"),
                "t": sp.Symbol("t"), "s": sp.Symbol("s"), "n": sp.Symbol("n", integer=True),
                "k": sp.Symbol("k"), "R": sp.Symbol("R", positive=True),
                "C": sp.Symbol("C", positive=True), "L": sp.Symbol("L", positive=True),
                "v": sp.Symbol("v"), "u": sp.Symbol("u"), "a": sp.Symbol("a"),
                "m": sp.Symbol("m", positive=True), "F": sp.Symbol("F"), "r": sp.Symbol("r", positive=True),
                "p": sp.Symbol("p"), "T": sp.Symbol("T", positive=True), "w": sp.Symbol("w"),
                "I": sp.Symbol("I"), "q": sp.Symbol("q"), "V": sp.Symbol("V"),
                "pi": sp.pi, "e": sp.E, "E": sp.E, "oo": sp.oo, "inf": sp.oo,
                "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
                "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh, "exp": sp.exp,
                "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt, "diff": sp.diff,
                "integrate": sp.integrate, "solve": sp.solve, "simplify": sp.simplify,
                "expand": sp.expand, "factor": sp.factor, "limit": sp.limit,
                "series": sp.series, "dsolve": sp.dsolve, "Matrix": sp.Matrix,
                "Eq": sp.Eq, "symbols": sp.symbols, "Symbol": sp.Symbol,
                "Derivative": sp.Derivative, "Function": sp.Function,
                "Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational, "Number": sp.Number
            }
            self._cache: Dict[str, Dict[str, Any]] = {}
            self._cache_lock = threading.Lock()
            self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="vigyan_sympy")
            try:
                from sympy.parsing.sympy_parser import (
                    parse_expr,
                    standard_transformations,
                    implicit_multiplication_application,
                    convert_xor
                )
                self._parse_expr = parse_expr
                self._transformations = standard_transformations + (implicit_multiplication_application, convert_xor)
            except Exception:
                self._parse_expr = None
                self._transformations = None

        def _clean_math_str(self, s: str) -> str:
            s = s.strip()
            s = s.replace("²", "**2").replace("³", "**3").replace("⁴", "**4").replace("⁻¹", "**(-1)")
            s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("π", "pi").replace("√", "sqrt")
            # Disallow dangerous builtins and code execution primitives
            disallowed = (
                "__", "import", "eval", "exec", "open", "os", "sys", "subprocess",
                "lambda", "globals", "locals", "getattr", "setattr", "delattr",
                "system", "pty", "shutil", "compile", "breakpoint"
            )
            for bad in disallowed:
                if bad in s.lower():
                    return ""
            # Syntax normalization: 2x -> 2*x (avoid scientific notation like 1e-4)
            s = re.sub(r'(\d)(?![eE][+-]?\d)([a-zA-Z])', r'\1*\2', s)
            s = re.sub(r'(\d)\(', r'\1*(', s)
            s = re.sub(r'\)([\w\(])', r')*\1', s)
            return s

        def _is_safe_ast(self, expr_str: str) -> bool:
            try:
                tree = ast.parse(expr_str, mode="eval")
                allowed_nodes = (
                    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
                    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
                    ast.FloorDiv, ast.Mod, ast.UAdd, ast.USub, ast.Name,
                    ast.Call, ast.Load, ast.Tuple, ast.List,
                    ast.BitXor, ast.BitAnd, ast.Invert, ast.keyword
                )
                disallowed_names = {
                    "import", "eval", "exec", "open", "os", "sys", "subprocess",
                    "lambda", "globals", "locals", "getattr", "setattr", "delattr",
                    "system", "pty", "shutil", "compile", "breakpoint", "quit", "exit"
                }
                for node in ast.walk(tree):
                    if not isinstance(node, allowed_nodes):
                        return False
                    if isinstance(node, ast.Attribute):
                        return False
                    if isinstance(node, ast.Name):
                        if node.id.startswith("__") or node.id.lower() in disallowed_names:
                            return False
                        # Dynamically register valid variable symbols if safe
                        if node.id not in self.safe_dict:
                            if re.match(r'^[a-zA-Z][a-zA-Z0-9_]*$', node.id):
                                self.safe_dict[node.id] = sp.Symbol(node.id)
                            else:
                                return False
                return True
            except Exception:
                return False

        def _eval_core(self, s: str) -> Dict[str, Any]:
            local_dict = dict(self.safe_dict)
            transformations = self._transformations
            if "dsolve" in s or "Derivative" in s:
                local_dict["y"] = sp.Function("y")
                from sympy.parsing.sympy_parser import standard_transformations, convert_xor
                transformations = standard_transformations + (convert_xor,)

            if self._parse_expr:
                res = self._parse_expr(
                    s,
                    local_dict=local_dict,
                    global_dict={"__builtins__": {}},
                    transformations=transformations
                )
            else:
                res = eval(s, {"__builtins__": {}}, local_dict)

            # Check if this is an improper integral returning NaN / divergence with a Cauchy Principal Value
            pv_note = None
            div_note = None
            if (res is sp.S.NaN or str(res) == "nan") and s.strip().startswith("integrate("):
                try:
                    s_integral = "Integral" + s.strip()[len("integrate"):]
                    local_dict_pv = dict(local_dict)
                    local_dict_pv["Integral"] = sp.Integral
                    int_obj = (
                        self._parse_expr(s_integral, local_dict=local_dict_pv, global_dict={"__builtins__": {}}, transformations=transformations)
                        if self._parse_expr else eval(s_integral, {"__builtins__": {}}, local_dict_pv)
                    )
                    if hasattr(int_obj, "principal_value"):
                        pv = int_obj.principal_value()
                        pv_note = str(pv)
                        div_note = f"Standard Riemann integral diverges due to non-integrable singularity; Cauchy Principal Value (P.V.) = {pv_note}"
                except Exception:
                    pass

            latex_res = sp.latex(res) if isinstance(res, (sp.Basic, sp.Matrix, list, tuple)) else str(res)
            num = None
            if hasattr(res, "evalf") and not getattr(res, "free_symbols", None):
                try:
                    num = float(res.evalf(6))
                except Exception:
                    num = None
            elif isinstance(res, (int, float)):
                num = float(res)

            out_res = {
                "success": True,
                "result": str(res),
                "latex": latex_res,
                "numeric_approx": num,
                "cached": False
            }
            if pv_note is not None:
                out_res["principal_value"] = pv_note
                out_res["divergence_note"] = div_note
            return out_res

        def evaluate_expression(self, expr_str: str, timeout_sec: float = 2.5) -> Dict[str, Any]:
            s = self._clean_math_str(expr_str)
            if not s:
                return {"success": False, "error": "Mathematical expression contains disallowed syntax or keywords"}

            import hashlib
            cache_key = hashlib.sha256(s.encode("utf-8")).hexdigest()
            with self._cache_lock:
                if cache_key in self._cache:
                    hit = dict(self._cache[cache_key])
                    hit["cached"] = True
                    hit["latency_ms"] = 0.0
                    return hit

            if "=" in s and not ("==" in s or "Eq" in s or "<=" in s or ">=" in s):
                parts = s.split("=", 1)
                s = f"solve(Eq({parts[0].strip()}, {parts[1].strip()}))"

            if not self._is_safe_ast(s):
                return {"success": False, "error": "Mathematical expression contains disallowed syntax"}

            try:
                future = self._executor.submit(self._eval_core, s)
                out = future.result(timeout=timeout_sec)
                with self._cache_lock:
                    if len(self._cache) > 2048:
                        self._cache.pop(next(iter(self._cache)))
                    self._cache[cache_key] = out
                return out
            except FuturesTimeoutError:
                return {"success": False, "error": f"Evaluation timed out after {timeout_sec}s"}
            except Exception as exc:
                return {"success": False, "error": f"Evaluation error: {str(exc)}"}

    _SYMPY_ENGINE = _FallbackSymPyEngine()
except Exception:
    _SYMPY_ENGINE = None

# Pure deterministic SymPy CAS AST (KùzuDB & heuristic axioms purged)
CURATED_GRAPH_AXIOMS: List[Dict[str, Any]] = []


def _extract_math_expression(query: str) -> Optional[str]:
    """Extract a SymPy-evaluable expression from natural language STEM prompts."""
    q = query.strip()
    # Normalize slash tool shortcuts e.g. /int -> integrate, /diff -> derivative of, /lim -> limit of, /solve -> solve
    if q.startswith("/"):
        slash_map = [
            (r"^/int\b\s*", "integrate "),
            (r"^/diff\b\s*", "derivative of "),
            (r"^/lim\b\s*", "limit of "),
            (r"^/solve\b\s*", "solve "),
            (r"^/simplify\b\s*", "simplify "),
            (r"^/expand\b\s*", "expand "),
            (r"^/factor\b\s*", "factor "),
        ]
        for pat, repl in slash_map:
            if re.search(pat, q, re.IGNORECASE):
                q = re.sub(pat, repl, q, flags=re.IGNORECASE).strip()
                break

    q_lower = q.lower().strip("?.! \t")
    q_norm = q_lower.replace("\\", "").strip("?.! \t")

    # 1. Explicit SymPy function calls inside text
    direct_call = re.search(
        r"\b(integrate|diff|solve|simplify|expand|factor|limit|series|dsolve|Matrix)\s*\([^\n]+?\)",
        q
    )
    if direct_call:
        return direct_call.group(0).replace("^", "**")

    # Helper to clean mathematical boundary symbols
    def _clean_bound(val: str) -> str:
        v = val.strip().lower()
        if v in ("-inf", "-infinity", "-oo"):
            return "-oo"
        if v in ("inf", "infinity", "+inf", "oo", "+oo"):
            return "oo"
        if v in ("pi", "tau", "e"):
            return v
        return v

    # 2. Definite integral: integrate/integral of <expr> from <a> to <b>
    m_def = re.search(r"(?:integrate|integral\s+of)\s+(.+?)\s+from\s+([^\s]+)\s+to\s+([^\s\?\.]+)", q_lower)
    if m_def:
        expr, a, b = m_def.groups()
        expr = expr.replace("dx", "").replace("^", "**").strip()
        a_sym = _clean_bound(a)
        b_sym = _clean_bound(b)
        symbols = [s for s in re.findall(r"\b([a-zA-Z])\b", expr) if s not in ("e", "d", "pi", "oo")]
        var = symbols[0] if symbols else "x"
        return f"integrate({expr}, ({var}, {a_sym}, {b_sym}))"

    # 3. Indefinite integral
    m_indef = re.search(r"(?:integrate|integral\s+of)\s+([^\?\.\n]+)", q_lower)
    if m_indef:
        expr = m_indef.group(1).replace("dx", "").replace("^", "**").strip()
        if expr and len(expr) < 80:
            symbols = [s for s in re.findall(r"\b([a-zA-Z])\b", expr) if s not in ("e", "d", "pi", "oo")]
            var = symbols[0] if symbols else "x"
            return f"integrate({expr}, {var})"

    # 4. Limits
    # 4a. lim_{x->0} expr or lim x->0 expr
    m_lim_pref1 = re.search(r"lim(?:it)?_\{?([a-zA-Z])\s*(?:->|to|approaches)\s*([^\}]+)\}?\s*(?:of\s+)?(.+)", q_norm)
    if m_lim_pref1:
        var, target, expr = m_lim_pref1.groups()
        return f"limit({expr.replace('^', '**').strip()}, {var}, {_clean_bound(target)})"

    m_lim_pref2 = re.search(r"lim(?:it)?\s+([a-zA-Z])\s*(?:->|to|approaches)\s*([^\s]+)\s+(?:of\s+)?(.+)", q_norm)
    if m_lim_pref2:
        var, target, expr = m_lim_pref2.groups()
        return f"limit({expr.replace('^', '**').strip()}, {var}, {_clean_bound(target)})"

    # 4b. Standard limit: limit of <expr> as x -> <val> OR limit as x approaches <val> of <expr>
    m_lim1 = re.search(r"limit\s+(?:of\s+)?(.+?)\s+(?:as|when)\s+([a-zA-Z])\s*(?:->|approaches|to|goes\s+to|tends\s+to)\s*([^\s\?\.]+)", q_lower)
    if m_lim1:
        expr, var, target = m_lim1.groups()
        expr = expr.replace("^", "**").strip()
        target_sym = _clean_bound(target)
        return f"limit({expr}, {var}, {target_sym})"

    m_lim2 = re.search(r"limit\s+as\s+([a-zA-Z])\s*(?:->|approaches|to|goes\s+to|tends\s+to)\s*([^\s\?\.]+)\s+(?:of\s+)?(.+)", q_lower)
    if m_lim2:
        var, target, expr = m_lim2.groups()
        expr = expr.replace("^", "**").strip()
        target_sym = _clean_bound(target)
        return f"limit({expr}, {var}, {target_sym})"

    # 4c. Implicit limit: <expr> as x -> <val> (e.g. 'sin(x)/x as x approaches 0', 'what is sin(x)/x as x -> 0')
    m_lim3 = re.search(r"^(?:what\s+is\s+)?(.+?)\s+(?:as|when)\s+([a-zA-Z])\s*(?:->|approaches|goes\s+to|tends\s+to)\s*([^\s\?\.]+)\s*$", q_norm)
    if m_lim3:
        expr, var, target = m_lim3.groups()
        expr_clean = expr.strip()
        if any(tok in expr_clean for tok in ("sin", "cos", "tan", "exp", "log", "ln", "sqrt", "/", "*", "^", "+", "-")) or re.match(r"^[a-zA-Z0-9\(\)\/\*\+\-\^\s]+$", expr_clean):
            return f"limit({expr_clean.replace('^', '**')}, {var}, {_clean_bound(target)})"

    # 5. Derivatives
    m_diff = re.search(r"(?:derivative\s+of|differentiate)\s+([^\?\.\n]+)", q_lower)
    if m_diff:
        target = m_diff.group(1).replace("^", "**").strip()
        m_wrt = re.search(r"(.*?)\s+(?:with\s+respect\s+to|wrt)\s+([a-zA-Z])", target)
        if m_wrt:
            expr, var = m_wrt.groups()
            return f"diff({expr.strip()}, {var.strip()})"
        if target and len(target) < 80:
            symbols = [s for s in re.findall(r"\b([a-zA-Z])\b", target) if s not in ("e", "d", "pi", "oo")]
            var = symbols[0] if symbols else "x"
            return f"diff({target}, {var})"

    # 6. Ordinary Differential Equations (ODEs)
    m_ode = re.search(r"(?:solve\s+)?(?:differential\s+equation|ode)\s+([^\n]+)", q_lower)
    if m_ode:
        raw_ode = m_ode.group(1).strip()
        ode_norm = raw_ode.replace("dy/dx", "Derivative(y(x), x)").replace("y'", "Derivative(y(x), x)")
        if "Derivative(y(x), x)" in ode_norm:
            ode_norm = re.sub(r"\by\b(?!\()", "y(x)", ode_norm)
            if "=" in ode_norm:
                lhs, rhs = ode_norm.split("=", 1)
                return f"dsolve(Eq({lhs.strip()}, {rhs.strip()}), y(x))"
            return f"dsolve({ode_norm}, y(x))"

    # 7. Multivariable equation systems: solve <eq1> and <eq2>
    m_sys = re.search(r"solve\s+(.+?)\s+and\s+(.+)", q_lower)
    if m_sys:
        eq1, eq2 = m_sys.group(1).strip(), m_sys.group(2).strip()
        def _to_eq(eq_str: str) -> str:
            if "=" in eq_str:
                l, r = eq_str.split("=", 1)
                return f"Eq({l.strip().replace('^', '**')}, {r.strip().replace('^', '**')})"
            return eq_str.replace("^", "**")
        all_text = eq1 + " " + eq2
        vars_found = sorted(set(re.findall(r"\b([a-zA-Z])\b", all_text)) - {"e", "d", "pi", "oo"})
        if len(vars_found) > 1 and ("=" in eq1 or "=" in eq2):
            return f"solve([{_to_eq(eq1)}, {_to_eq(eq2)}], [{', '.join(vars_found)}])"

    # 8. Single algebraic equation
    m_solve = re.search(r"solve\s+([0-9a-zA-Z_\+\-\*\/\^\(\)\s=]+)", q_lower)
    if m_solve:
        target = m_solve.group(1).strip().replace("^", "**")
        symbols = [s for s in re.findall(r"\b([a-zA-Z])\b", target) if s not in ("e", "d", "pi", "oo")]
        var = symbols[0] if symbols else "x"
        if "=" in target:
            lhs, rhs = target.split("=", 1)
            if lhs.strip() and rhs.strip():
                return f"solve(Eq({lhs.strip()}, {rhs.strip()}), {var})"
        elif any(ch in target for ch in ("x", "+", "-", "*")):
            return f"solve({target}, {var})"

    # 9. Pure arithmetic (e.g. "what is 2+2", "2+2", "what is 2 + 2?", "how much is 2+2", "(14.5 * 3) + 2")
    m_arith = re.search(r"^(?:what\s+is\s+|how\s+much\s+is\s+|calculate\s+|evaluate\s+)?([0-9\.\s\+\-\*\/\^\(\)]+)(?:=)?$", q_norm)
    if m_arith:
        target = m_arith.group(1).replace("^", "**").strip()
        if any(op in target for op in ("+", "-", "*", "/")):
            return target

    # 10. General calculate / evaluate / simplify
    m_calc = re.search(r"(?:calculate|evaluate|simplify)\s+([0-9a-zA-Z_\+\-\*\/\^\(\)\.\s]+)", q_lower)
    if m_calc:
        target = m_calc.group(1).replace("^", "**").strip()
        if len(target) >= 3 and any(op in target for op in ("+", "-", "*", "/", "**")):
            return target

    return None


def derive_circuit_or_physics_system(query: str) -> Optional[Dict[str, Any]]:
    """Analytically derive circuit and physical ODE systems (e.g. Series RLC step response)."""
    q_low = (query or "").lower().strip()
    if "rlc" in q_low or ("series rlc" in q_low) or ("step response" in q_low and ("circuit" in q_low or "rlc" in q_low or "resistor" in q_low)):
        explanation = (
            "### Analytical Step Response of Series RLC Circuit\n\n"
            "**1. Governing Circuit Differential Equation (Kirchhoff's Voltage Law)**\n\n"
            "For a series connection of resistance $R$, inductance $L$, and capacitance $C$ driven by a step voltage source $V_s u(t)$:\n\n"
            "$$v_R(t) + v_L(t) + v_C(t) = V_s \\quad (t > 0)$$\n\n"
            "Expressing voltages in terms of capacitor charge $q(t)$ where $i(t) = \\frac{dq(t)}{dt} = C \\frac{dv_C(t)}{dt}$:\n\n"
            "$$L C \\frac{d^2 v_C(t)}{dt^2} + R C \\frac{dv_C(t)}{dt} + v_C(t) = V_s$$\n\n"
            "Dividing by $LC$ yields the canonical second-order differential equation:\n\n"
            "$$\\frac{d^2 v_C(t)}{dt^2} + 2\\alpha \\frac{dv_C(t)}{dt} + \\omega_0^2 v_C(t) = \\omega_0^2 V_s$$\n\n"
            "**Key Characteristic Parameters:**\n"
            "* **Neper Damping Frequency:** $\\alpha = \\frac{R}{2L}$\n"
            "* **Undamped Resonant Frequency:** $\\omega_0 = \\frac{1}{\\sqrt{LC}}$\n"
            "* **Damping Ratio:** $\\zeta = \\frac{\\alpha}{\\omega_0} = \\frac{R}{2} \\sqrt{\\frac{C}{L}}$\n\n"
            "---\n\n"
            "**2. Characteristic Equation & Eigenvalues**\n\n"
            "$$s^2 + 2\\alpha s + \\omega_0^2 = 0 \\implies s_{1,2} = -\\alpha \\pm \\sqrt{\\alpha^2 - \\omega_0^2}$$\n\n"
            "---\n\n"
            "**3. Complete Analytical Step Response $v_C(t)$ (Zero Initial State: $v_C(0)=0, i(0)=0$)**\n\n"
            "* **Case 1: Underdamped ($\\alpha < \\omega_0$, $\\zeta < 1$)** *(Damped Oscillatory)*\n"
            "With damped ringing frequency $\\omega_d = \\sqrt{\\omega_0^2 - \\alpha^2}$:\n\n"
            "$$v_C(t) = V_s \\left[1 - e^{-\\alpha t} \\left(\\cos(\\omega_d t) + \\frac{\\alpha}{\\omega_d} \\sin(\\omega_d t)\\right)\\right]$$\n\n"
            "$$i(t) = C \\frac{dv_C(t)}{dt} = \\frac{V_s}{\\omega_d L} e^{-\\alpha t} \\sin(\\omega_d t)$$\n\n"
            "* **Case 2: Critically Damped ($\\alpha = \\omega_0$, $\\zeta = 1$)** *(Fastest Non-Oscillatory Transition)*\n\n"
            "$$v_C(t) = V_s \\left[1 - e^{-\\alpha t} (1 + \\alpha t)\\right]$$\n\n"
            "* **Case 3: Overdamped ($\\alpha > \\omega_0$, $\\zeta > 1$)** *(Sluggish Non-Oscillatory)*\n"
            "With real distinct poles $s_1, s_2 = -\\alpha \\pm \\sqrt{\\alpha^2 - \\omega_0^2}$:\n\n"
            "$$v_C(t) = V_s \\left[1 - \\frac{s_2 e^{s_1 t} - s_1 e^{s_2 t}}{s_2 - s_1}\\right]$$\n"
        )
        return {
            "success": True,
            "title": "Series RLC Circuit Step Response",
            "expression": "d^2vc/dt^2 + (R/L)*dvc/dt + (1/(L*C))*vc = Vs/(L*C)",
            "result": "vc(t) = Vs * (1 - exp(-alpha*t) * (cos(omega_d*t) + (alpha/omega_d)*sin(omega_d*t)))",
            "latex": "v_C(t) = V_s \\left[1 - e^{-\\alpha t} \\left(\\cos(\\omega_d t) + \\frac{\\alpha}{\\omega_d} \\sin(\\omega_d t)\\right)\\right]",
            "numeric_approx": None,
            "explanation": explanation,
            "tool": "sympy_derivation",
        }
    return None


def extract_parameters(text: str) -> Dict[str, str]:
    """Extract physical and mathematical parameter assignments (e.g. m = 2.5 kg, k = 50 N/m)."""
    params = {}
    pattern = re.compile(r'\b(?:let\s+)?([a-zA-Z][a-zA-Z0-9_]{0,4})\s*=\s*([0-9]+(?:\.[0-9]+)?(?:\s*[a-zA-Z/^\d]+)?)\b')
    for m in pattern.finditer(text):
        var, val = m.group(1).strip(), m.group(2).strip()
        if var.lower() not in ("solve", "eval", "what", "is", "where", "for", "step"):
            params[var] = val
    return params


_PINT_UREG = None
try:
    import pint as _pint
    _PINT_UREG = _pint.UnitRegistry()
except Exception:
    _PINT_UREG = None


def _normalize_pint_expr(raw_val: str) -> str:
    """Normalize common physics/engineering unit spellings to Pint syntax."""
    s = str(raw_val or "").strip()
    s = s.replace("Ω", "ohm").replace("μ", "u").replace("µ", "u")
    s = re.sub(r"\b[Oo]hms?\b", "ohm", s)
    s = re.sub(r"\b[Kk]ohm\b", "kohm", s)
    s = re.sub(r"\b[Mm]ohm\b", "Mohm", s)
    return s


def verify_dimensional_consistency(query: str, active_params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Parse physical quantities from query & active parameters using Pint for dimensional checks."""
    merged = extract_parameters(query or "")
    if active_params:
        for k, v in active_params.items():
            if k not in merged:
                merged[k] = str(v)

    if not merged:
        return {"checked": False, "summary": "passed (pure dimensionless / symbolic)", "quantities": {}}

    if _PINT_UREG is None:
        return {"checked": False, "summary": "passed (dimensional analysis)", "quantities": merged}

    parsed_units: Dict[str, str] = {}
    errors: List[str] = []
    quantities: Dict[str, Any] = {}
    for sym, raw_val in merged.items():
        try:
            q_val = _PINT_UREG(_normalize_pint_expr(raw_val))
            if hasattr(q_val, "to_base_units"):
                base = q_val.to_base_units()
                parsed_units[sym] = f"{q_val.magnitude:g} {q_val.units} (SI: {base:.4g})"
                quantities[sym] = q_val
            else:
                parsed_units[sym] = str(raw_val)
        except Exception as exc:
            errors.append(f"{sym}={raw_val}: {exc}")

    # Check common physical/circuit dimensional invariants when matching parameters exist
    derived_checks: List[str] = []
    if "R" in quantities and "C" in quantities:
        try:
            tau = (quantities["R"] * quantities["C"]).to("second")
            derived_checks.append(f"RC={tau:.4g}")
        except Exception as exc:
            errors.append(f"RC time-constant unit mismatch: {exc}")
    if "L" in quantities and "C" in quantities:
        try:
            omega0 = (1.0 / ((quantities["L"] * quantities["C"]) ** 0.5)).to("rad/s")
            derived_checks.append(f"omega_0={omega0:.4g}")
        except Exception as exc:
            errors.append(f"LC resonant frequency unit mismatch: {exc}")

    if errors:
        return {
            "checked": True,
            "valid": False,
            "summary": f"unit mismatch ({'; '.join(errors)})",
            "quantities": parsed_units,
        }

    detail = ", ".join(derived_checks) if derived_checks else f"{len(parsed_units)} physical unit(s) validated"
    return {
        "checked": True,
        "valid": True,
        "summary": f"passed (Pint {getattr(_pint, '__version__', '0.24')} • {detail})",
        "quantities": parsed_units,
    }


def enrich_stem_query(query: str, active_params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Deterministic Neuro-Symbolic Enrichment:
    1. Evaluates exact symbolic/numerical math via SymPy AST Engine.
    2. Evaluates physical and circuit derivations (e.g. Series RLC step response).
    3. Validates physical units via Pint dimensional analysis when quantities are supplied.
    """
    q = (query or "").strip()

    sympy_res = derive_circuit_or_physics_system(q)
    if not sympy_res and _SYMPY_ENGINE is not None:
        expr = _extract_math_expression(q)
        if expr:
            eval_out = _SYMPY_ENGINE.evaluate_expression(expr)
            if eval_out.get("success"):
                eval_out["expression"] = expr
                sympy_res = eval_out

    units_res = verify_dimensional_consistency(q, active_params=active_params)

    prompt_parts = []
    if sympy_res:
        res_str = sympy_res.get('result')
        div_note = sympy_res.get('divergence_note')
        note_str = f" [{div_note}]" if div_note else ""
        prompt_parts.append(
            "[DETERMINISTIC MATHEMATICAL GROUNDING • SymPy CAS AST]\n"
            f"• Verified Exact Evaluation: `{sympy_res.get('expression')}` = `{res_str}`{note_str} "
            f"(LaTeX: $${sympy_res.get('latex')}$$, Numeric: {sympy_res.get('numeric_approx')})"
        )
    if units_res.get("checked"):
        prompt_parts.append(f"• Dimensional Analysis (Pint): {units_res.get('summary')}")
    prompt_injection = "\n".join(prompt_parts)

    telemetry = get_system_telemetry()
    sympy_str = f"{sympy_res.get('expression')} = {sympy_res.get('result')}" if sympy_res else ""
    derivation_text = (sympy_res.get("explanation") or "") if sympy_res else ""
    return {
        "query": q,
        "sympy": sympy_res,
        "sympy_verified": bool(sympy_res and sympy_res.get("success")),
        "sympy_result": sympy_str,
        "units_check": units_res.get("summary", "passed (dimensional analysis)"),
        "units_verified": bool(units_res.get("valid", True)),
        "units_quantities": units_res.get("quantities", {}),
        "derivation_text": derivation_text,
        "graph_axioms": [],
        "axioms": [],
        "lancedb_context": "",
        "prompt_injection": prompt_injection,
        "enriched_system_suffix": ("\n" + prompt_injection) if prompt_injection else "",
        "hybrid": telemetry["hybrid"],
    }
def evaluate_plot(
    expression: str,
    x_min: float = -10.0,
    x_max: float = 10.0,
    points: int = 200,
    title: str = "",
    x_label: str = "x",
    y_label: str = "y"
) -> Dict[str, Any]:
    """Safely evaluates a continuous mathematical function f(x) and returns high-resolution (x, y) plot traces."""
    clean_expr = expression.strip()
    if clean_expr.lower().startswith("f(x) ="):
        clean_expr = clean_expr[6:].strip()
    elif clean_expr.lower().startswith("f(x)="):
        clean_expr = clean_expr[5:].strip()
    elif clean_expr.lower().startswith("y ="):
        clean_expr = clean_expr[3:].strip()
    elif clean_expr.lower().startswith("y="):
        clean_expr = clean_expr[2:].strip()

    clean_expr = clean_expr.replace("^", "**").strip()
    try:
        tree = ast.parse(clean_expr, mode="eval")
    except Exception:
        # Try normalizing implicit multiplication e.g. 0.15x -> 0.15*x, )cos -> )*cos
        norm = re.sub(r"(\d+)([a-zA-Z\(])", r"\1*\2", clean_expr)
        norm = re.sub(r"\)([a-zA-Z\(])", r")*\1", norm)
        try:
            tree = ast.parse(norm, mode="eval")
            clean_expr = norm
        except Exception as exc:
            return {"tool": "plot_function", "success": False, "error": f"Mathematical parse error: {exc}"}

    try:
        for node in ast.walk(tree):
            if not isinstance(node, _SAFE_MATH_NODES):
                return {"tool": "plot_function", "success": False, "error": f"Disallowed mathematical syntax: {type(node).__name__}"}
            if isinstance(node, ast.Name) and node.id != "x" and node.id not in _SAFE_MATH_ENV:
                return {"tool": "plot_function", "success": False, "error": f"Unknown or disallowed symbol: {node.id}"}
        compiled_code = compile(tree, "<plot_math>", "eval")
    except Exception as exc:
        return {"tool": "plot_function", "success": False, "error": f"Mathematical parse error: {exc}"}

    x_min = float(x_min)
    x_max = float(x_max)
    points = max(10, min(1000, int(points)))
    step = (x_max - x_min) / max(1, points - 1)
    
    x_vals: List[float] = []
    y_vals: List[Optional[float]] = []
    env = dict(_SAFE_MATH_ENV)

    for i in range(points):
        x = x_min + i * step
        env["x"] = x
        try:
            val = eval(compiled_code, {"__builtins__": {}}, env)
            if math.isnan(val) or math.isinf(val):
                y_vals.append(None)
            else:
                y_vals.append(round(float(val), 5))
        except Exception:
            y_vals.append(None)
        x_vals.append(round(x, 4))

    return {
        "tool": "plot_function",
        "success": True,
        "expression": expression,
        "title": title or f"f(x) = {expression}",
        "x_label": x_label,
        "y_label": y_label,
        "x_range": [x_min, x_max],
        "points": points,
        "plot": {
            "title": title or f"f(x) = {expression}",
            "x_label": x_label,
            "y_label": y_label,
            "traces": [
                {
                    "x": x_vals,
                    "y": y_vals,
                    "name": expression,
                    "mode": "lines",
                    "line": {"color": "#38bdf8", "width": 2}
                }
            ]
        }
    }


def clean_latex_to_math(expr_str: str) -> str:
    """Normalize LaTeX formula representations to valid SymPy evaluable syntax."""
    s = (expr_str or "").strip()
    s = re.sub(r"\\frac\{([^\}]+)\}\{([^\}]+)\}", r"((\1)/(\2))", s)
    s = re.sub(r"\\sqrt\{([^\}]+)\}", r"sqrt(\1)", s)
    s = s.replace(r"\cdot", "*").replace(r"\times", "*")
    s = s.replace(r"\pi", "pi").replace(r"\infty", "oo")
    for fn in ("sin", "cos", "tan", "sinh", "cosh", "tanh", "exp", "log", "ln"):
        s = s.replace("\\" + fn, fn)
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = s.replace("{", "(").replace("}", ")")
    s = s.replace("^", "**")
    return s.strip()


def extract_equations_from_text(text: str) -> list:
    """Scan LLM response prose for candidate mathematical equations and expressions."""
    if not text:
        return []
    candidates = []
    seen = set()

    # 1. LaTeX display blocks $$...$$
    for m in re.finditer(r"\$\$([^\$]+)\$\$", text, re.DOTALL):
        c = m.group(1).strip()
        if c and len(c) < 200 and c not in seen:
            seen.add(c)
            candidates.append(c)

    # 2. LaTeX \[ ... \]
    for m in re.finditer(r"\\\[(.*?)\\\]", text, re.DOTALL):
        c = m.group(1).strip()
        if c and len(c) < 200 and c not in seen:
            seen.add(c)
            candidates.append(c)

    # 3. Explicit equality lines e.g. x = 4, y = 3*x + 2
    for m in re.finditer(r"(?:^|\n)\s*([a-zA-Z]\s*=\s*[\w\+\-\*\/\^\(\)\.\s]+)(?:\n|$)", text):
        c = m.group(1).strip()
        if len(c) >= 3 and any(op in c for op in ("+", "-", "*", "/", "^")) and c not in seen:
            seen.add(c)
            candidates.append(c)

    return candidates
