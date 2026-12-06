// SanTTos Farm.exe — lançador com o ícone do SanTTos Farm.
//
// Não leva o programa dentro dele: abre o app que está na mesma pasta
// (.venv\Scripts\pythonw.exe -m prototype.app). Assim, atualizar os arquivos .py
// não exige gerar o .exe de novo.
//
// Primeira vez sem .venv (ou faltando biblioteca): roda INSTALAR.bat numa janela.
// Se o app fechar com erro, mostra a mensagem e grava data\erro-ao-abrir.txt.
// Na primeira abertura pergunta se quer um atalho na área de trabalho.
//
// Gerar de novo no Windows: tools\launcher\GERAR-EXE.bat (usa o csc.exe do .NET Framework 4).
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;

[assembly: AssemblyTitle("SanTTos Farm")]
[assembly: AssemblyProduct("SanTTos Farm")]
[assembly: AssemblyDescription("Abre o SanTTos Farm")]
[assembly: AssemblyVersion("0.9.0.0")]
[assembly: AssemblyFileVersion("0.9.0.0")]

static class Launcher
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr owner, string text, string caption, uint type);

    const string Title = "SanTTos Farm";
    const uint ICON_ERROR = 0x10, ICON_QUESTION = 0x20, ICON_INFO = 0x40, YES_NO = 0x04;
    const int YES = 6;

    static void Say(string text, uint icon) { MessageBoxW(IntPtr.Zero, text, Title, icon); }

    static int Run(string file, string args, string dir, bool hidden, StringBuilder errors)
    {
        var info = new ProcessStartInfo(file, args);
        info.WorkingDirectory = dir;
        info.UseShellExecute = false;
        info.CreateNoWindow = hidden;
        if (errors != null) info.RedirectStandardError = true;
        using (var process = new Process())
        {
            process.StartInfo = info;
            if (errors != null)
            {
                process.ErrorDataReceived += delegate (object sender, DataReceivedEventArgs e)
                {
                    if (e.Data == null) return;
                    lock (errors)
                    {
                        errors.AppendLine(e.Data);
                        if (errors.Length > 40000) errors.Remove(0, errors.Length - 40000);
                    }
                };
            }
            process.Start();
            if (errors != null) process.BeginErrorReadLine();
            process.WaitForExit();
            return process.ExitCode;
        }
    }

    static bool LibrariesOk(string python, string dir)
    {
        try { return Run(python, "-c \"import tkinter; from PIL import Image, ImageTk; import mss\"", dir, true, null) == 0; }
        catch { return false; }
    }

    static void OfferShortcut(string dir, string exe)
    {
        string marker = Path.Combine(dir, "data", "atalho-perguntado.txt");
        if (File.Exists(marker)) return;
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(marker));
            File.WriteAllText(marker, "Apague este arquivo para o SanTTos Farm.exe perguntar de novo sobre o atalho.");
        }
        catch { return; }
        if (MessageBoxW(IntPtr.Zero, "Criar um atalho do SanTTos Farm na área de trabalho?", Title, YES_NO | ICON_QUESTION) != YES)
            return;
        try
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(shellType);
            object link = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell,
                                                 new object[] { Path.Combine(desktop, "SanTTos Farm.lnk") });
            Type linkType = link.GetType();
            linkType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, link, new object[] { exe });
            linkType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, link, new object[] { dir });
            linkType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, link, new object[] { exe + ",0" });
            linkType.InvokeMember("Description", BindingFlags.SetProperty, null, link, new object[] { "Abrir o SanTTos Farm" });
            linkType.InvokeMember("Save", BindingFlags.InvokeMethod, null, link, null);
        }
        catch (Exception exc)
        {
            Say("Não consegui criar o atalho: " + exc.Message, ICON_INFO);
        }
    }

    [STAThread]
    static int Main()
    {
        string exe = Assembly.GetExecutingAssembly().Location;
        string dir = Path.GetDirectoryName(exe);
        if (!File.Exists(Path.Combine(dir, "prototype", "app.py")))
        {
            Say("Deixe o SanTTos Farm.exe dentro da pasta SanTTos-Farm (junto do INICIAR.bat).\n\n" +
                "Para ter um ícone na área de trabalho, use um atalho em vez de mover o .exe.", ICON_ERROR);
            return 1;
        }
        string python = Path.Combine(dir, ".venv", "Scripts", "pythonw.exe");
        if (!File.Exists(python) || !LibrariesOk(python, dir))
        {
            string installer = Path.Combine(dir, "INSTALAR.bat");
            Run(Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe", "/c \"\"" + installer + "\"\"", dir, false, null);
            if (!File.Exists(python) || !LibrariesOk(python, dir))
            {
                Say("A instalação não terminou. Abra o INSTALAR.bat e veja a mensagem (e o arquivo instalacao.log).", ICON_ERROR);
                return 1;
            }
        }
        OfferShortcut(dir, exe);

        var errors = new StringBuilder();
        int code;
        try { code = Run(python, "-m prototype.app", dir, true, errors); }
        catch (Exception exc)
        {
            Say("Não consegui abrir o app: " + exc.Message, ICON_ERROR);
            return 1;
        }
        if (code != 0)
        {
            string text;
            lock (errors) text = errors.ToString();
            string file = Path.Combine(dir, "data", "erro-ao-abrir.txt");
            try { Directory.CreateDirectory(Path.GetDirectoryName(file)); File.WriteAllText(file, text, Encoding.UTF8); }
            catch { }
            string tail = text.Length > 1500 ? "..." + text.Substring(text.Length - 1500) : text;
            Say("O SanTTos Farm fechou com erro.\n\n" + tail.Trim() + "\n\nTexto completo: data\\erro-ao-abrir.txt", ICON_ERROR);
        }
        return code;
    }
}
