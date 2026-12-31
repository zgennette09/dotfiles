pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Caelestia.Config
import Caelestia.Scheme
import qs.components
import qs.services

StyledRect {
    id: root

    required property ScreenState screenState
    readonly property int agentsTab: [Config.dashboard.showDashboard, Config.dashboard.showMedia,
                                      Config.dashboard.showPerformance, Config.dashboard.showWeather].filter(value => value).length

    objectName: "taskbarAgentDesktop"
    implicitWidth: Tokens.sizes.bar.innerWidth
    implicitHeight: content.implicitHeight + Tokens.padding.small * 2
    radius: Tokens.rounding.full
    color: Colours.tPalette.surfaceContainer

    StateLayer {
        radius: root.radius
        onClicked: {
            if (!root.Config.dashboard.enabled) {
                AgentStatus.openOverview();
                return;
            }
            if (root.screenState.dashboard && root.screenState.dashboardTab === root.agentsTab) {
                root.screenState.dashboard = false;
            } else {
                root.screenState.dashboardTab = root.agentsTab;
                root.screenState.dashboard = true;
            }
        }
    }

    ColumnLayout {
        id: content
        anchors.centerIn: parent
        spacing: Tokens.spacing.extraSmall

        MaterialIcon {
            Layout.alignment: Qt.AlignHCenter
            text: "account_tree"
            color: AgentStatus.waiting > 0 ? Colours.palette.error :
                   AgentStatus.running > 0 ? Colours.palette.primary : Colours.palette.onSurfaceVariant
            fontStyle: Tokens.font.icon.small
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            visible: AgentStatus.available && AgentStatus.running > 0
            text: AgentStatus.running.toString()
            color: Colours.palette.primary
            font: Tokens.font.body.small
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            visible: AgentStatus.available && AgentStatus.waiting > 0
            text: "!" + AgentStatus.waiting.toString()
            color: Colours.palette.error
            font: Tokens.font.body.small
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            visible: AgentStatus.available && AgentStatus.recorded > 0
            text: "~" + AgentStatus.recorded.toString()
            color: Colours.palette.onSurfaceVariant
            font: Tokens.font.body.small
        }
    }
}
