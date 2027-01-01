// Only used by test_setup.py. This fixture checks the Python CLI contract.
using System;
using System.IO;
class MockRuntime {
    static int Main(string[] args) {
        if (args.Length != 6 || args[0] != "-I" || args[1] != "-B" || args[2] != "-X" ||
            args[3] != "utf8" || args[4] != Path.Combine(Environment.CurrentDirectory,"server.py")) return 71;
        string root = Environment.GetEnvironmentVariable("INK_HOME");
        string db = Path.Combine(root, "Profiles", "default", "studio.sqlite3");
        string mode = args[5], failure = Environment.GetEnvironmentVariable("MOCK_FAILURE");
        string flag = Path.Combine(root, "running");
        string build = File.ReadAllText(args[4]);
        bool probe = Path.GetFileName(root).StartsWith(".check-");
        if (mode == "--stop") {
            if (failure == "busy") return 31;
            File.Delete(flag);
        } else if (mode == "--quiet") File.WriteAllText(flag, build);
        else if (mode == "--check") {
            if (failure == "probe" && probe) return 41;
            if ((failure == "target" && !probe) || !File.Exists(db) || build == "3")
                File.Copy("data.fixture", db, true);
            if (failure == "target" && !probe) return 42;
        } else return 72;
        return 0;
    }
}