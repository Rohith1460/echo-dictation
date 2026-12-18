// Echo.exe: starts the bundled runtime with the app. Built with the C# compiler that ships with Windows.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Launcher
{
    [STAThread]
    static void Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        var start = new ProcessStartInfo(Path.Combine(root, "runtime", "pythonw.exe"), "-I \"" + Path.Combine(root, "app", "app", "main.py") + "\"" + (Array.IndexOf(args, "--background") >= 0 ? " --background" : ""));
        start.UseShellExecute = false;
        start.WorkingDirectory = Path.Combine(root, "app");
        // history, settings and the voice profile live in the user's own folder, not next to the program
        start.EnvironmentVariables["ECHO_DATA"] = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Echo");
        start.EnvironmentVariables["ECHO_EXE"] = Application.ExecutablePath;
        start.EnvironmentVariables["HF_HUB_OFFLINE"] = "1";
        try { Process.Start(start); }
        catch (Exception e) { MessageBox.Show("Echo could not start.\n\n" + e.Message, "Echo", MessageBoxButtons.OK, MessageBoxIcon.Error); }
    }
}
