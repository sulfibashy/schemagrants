"""schemagrants: schema-based access control as code, for any data platform."""

from schemagrants.core import Access, Binding, Grant
from schemagrants.desired import build_bindings
from schemagrants.planner import Plan, make_plan
from schemagrants.spec import Spec, SpecError, load_spec

__version__ = "0.1.0"

__all__ = [
    "Access",
    "Binding",
    "Grant",
    "Plan",
    "Spec",
    "SpecError",
    "__version__",
    "build_bindings",
    "load_spec",
    "make_plan",
]
