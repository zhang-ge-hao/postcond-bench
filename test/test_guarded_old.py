"""Compile and execute wrappers generated from small, self-contained contracts."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.jml.test_jml_trans import rewrite_java_source


class GuardedOldTest(unittest.TestCase):
    def run_java(self, methods, checks):
        source = "public class Probe {\n" + methods + """
    public static void main(String[] args) {
""" + checks + """
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Probe.java"
            path.write_text(rewrite_java_source(source), encoding="utf-8")
            subprocess.run(["javac", "Probe.java"], cwd=tmp, check=True)
            subprocess.run(["java", "-ea", "Probe"], cwd=tmp, check=True)

    def test_nullable_argument_and_entry_value(self):
        self.run_java(r"""
    //@ ensures \old(a) != null ==> \result == \old(a.length);
    public static int size(int /*@ nullable */ [] a) {
        return a == null ? 0 : a.length;
    }
    //@ ensures \old(a) == null || \result == \old(a[0]);
    public static int take(int[] a) { return a == null ? -1 : a[0]++; }
""", """
        assert size(new int[3]) == 3;
        assert size(null) == 0;
        assert take(null) == -1;
        int[] a = {1010};
        assert take(a) == 1010 && a[0] == 1011;
""")

    def test_nested_branches_and_value_equality(self):
        self.run_java(r"""
    //@ ensures \old(a) == null ? true : \old(a[0]) == \old(a[1]);
    public static void equal(int[] a) {}
    //@ ensures \old(a) != null && \old(a[0]) > 0 ==> \result;
    public static boolean positive(int[] a) { return a != null && a[0] > 0; }
    //@ ensures \old(a) != null ? \result == \old(a[0]) : \result == null;
    public static Object pop(Object[] a) {
        if (a == null) return null;
        Object value = a[0];
        a[0] = null;
        return value;
    }
""", """
        equal(null);
        equal(new int[]{1000, 1000});
        assert !positive(null) && positive(new int[]{1});
        Object item = new Object();
        assert pop(null) == null && pop(new Object[]{item}) == item;
        try {
            equal(new int[]{1, 2});
            throw new IllegalStateException("expected a failed postcondition");
        } catch (AssertionError expected) {}
""")

    def test_multiple_uses_and_post_state_guard(self):
        self.run_java(r"""
    //@ ensures \old(a) == null || \old(a.length) > 0;
    //@ ensures \old(a.length) > 0;
    public static void required(int[] a) {}
    //@ ensures \old(first) ==> \result == \old(a[0]);
    //@ ensures \old(second) ==> \result == \old(a[0]);
    public static int either(boolean first, boolean second, int[] a) {
        return first || second ? a[0]++ : 0;
    }
    //@ ensures \result != 0 ==> \result == \old(a[0]);
    public static int post(int[] a) { return a[0]++; }
""", """
        try {
            required(null);
            throw new IllegalStateException("unguarded use needs the snapshot");
        } catch (NullPointerException expected) {}
        assert either(false, false, null) == 0;
        assert either(true, false, new int[]{1}) == 1;
        assert either(false, true, new int[]{2}) == 2;
        assert post(new int[]{3}) == 3;
""")

    def test_member_names_are_not_snapshot_references(self):
        self.run_java(r"""
    int __old_a_length = 2;
    int __old_a_length() { return 2; }
    //@ ensures \old(a) == null || \old(a.length) == this.__old_a_length;
    //@ ensures \old(a) == null || \old(a.length) == __old_a_length();
    public void check(int[] a) {}
""", """
        new Probe().check(new int[2]);
        new Probe().check(null);
""")

    def test_nullable_boolean_must_not_be_unboxed_before_call(self):
        self.run_java(r"""
    //@ ensures \old(b) ==> \result == \old(a.length);
    public static int check(/*@ nullable */ Boolean b, int[] a) {
        if (b == null) throw new IllegalArgumentException();
        return a.length;
    }
""", """
        try {
            check(null, new int[2]);
            throw new IllegalStateException("expected original exception");
        } catch (IllegalArgumentException expected) {}
""")

    def test_chained_array_guards(self):
        self.run_java(r"""
    //@ ensures \old(a) == null || \old(a.length) == 0 || \result == \old(a[0]);
    public static int check(int[] a) {
        return a == null || a.length == 0 ? -1 : a[0]++;
    }
""", """
        assert check(null) == -1;
        assert check(new int[0]) == -1;
        assert check(new int[]{42}) == 42;
""")

    def test_length_field_is_not_array_length(self):
        self.run_java(r"""
    Integer length;
    //@ ensures \old(p.length) == 0 || \result == \old(a[0]);
    public static int read(Probe p, int[] a) {
        if (p.length == null) throw new IllegalArgumentException();
        return a[0];
    }
""", """
        try {
            read(new Probe(), new int[]{1});
            throw new IllegalStateException("expected original exception");
        } catch (IllegalArgumentException expected) {}
""")
