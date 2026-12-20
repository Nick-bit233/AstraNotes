#pragma once
#include <QJsonObject>

class QWidget;

QString desktopPython(const QString &home);
// Empty on cancel. Reopening from the title bar changes the next startup only.
QJsonObject checkInstallation(const QString &home, bool testing, QWidget *parent = nullptr);
