pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Caelestia.Config
import Caelestia.Scheme
import qs.components
import qs.services

Item {
    id: root

    property string agentChoice: "auto"

    objectName: "dashboardAgents"
    implicitWidth: 570
    implicitHeight: content.implicitHeight

    function statusColor(status: string): color {
        if (status.indexOf("approval") !== -1 || status === "Needs attention" || status === "Failed")
            return Colours.palette.error;
        if (status === "Waiting for input")
            return Colours.palette.tertiary;
        if (status === "Running")
            return Colours.palette.primary;
        if (status === "Completed")
            return Colours.palette.secondary;
        return Colours.palette.onSurfaceVariant;
    }

    ColumnLayout {
        id: content

        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Tokens.spacing.medium

        RowLayout {
            Layout.fillWidth: true
            spacing: Tokens.spacing.small

            CountCard {
                Layout.fillWidth: true
                icon: "play_arrow"
                label: "Running"
                count: AgentStatus.running
                accent: Colours.palette.primary
            }
            CountCard {
                Layout.fillWidth: true
                icon: "priority_high"
                label: "Needs attention"
                count: AgentStatus.waiting
                accent: Colours.palette.error
            }
            CountCard {
                Layout.fillWidth: true
                icon: "history"
                label: "Recorded active"
                count: AgentStatus.recorded
                accent: Colours.palette.onSurfaceVariant
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Tokens.spacing.small

            StyledText {
                Layout.fillWidth: true
                text: AgentStatus.connectionText
                color: Colours.palette.onSurfaceVariant
                font: Tokens.font.body.small
                elide: Text.ElideRight
            }
            Action {
                label: "Orchestration"
                icon: "account_tree"
                onClicked: AgentStatus.openSwarm("")
            }
        }

        StyledRect {
            Layout.fillWidth: true
            implicitHeight: quotas.implicitHeight + Tokens.padding.medium * 2
            radius: Tokens.rounding.medium
            color: Colours.tPalette.surfaceContainer

            ColumnLayout {
                id: quotas
                anchors.fill: parent
                anchors.margins: Tokens.padding.medium
                spacing: Tokens.spacing.small

                StyledText {
                    text: "Subscription usage"
                    font: Tokens.font.title.small
                }
                StyledText {
                    visible: !AgentStatus.available || !AgentStatus.snapshot.quotaAvailable
                    text: "Codex usage unavailable or cached"
                    color: Colours.palette.onSurfaceVariant
                }
                StyledText {
                    visible: !AgentStatus.available || !AgentStatus.snapshot.agyQuotaAvailable
                    text: "Antigravity usage unavailable or cached"
                    color: Colours.palette.onSurfaceVariant
                }
                Repeater {
                    model: AgentStatus.available ? AgentStatus.snapshot.quota : []
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Tokens.spacing.medium

                        StyledText {
                            Layout.preferredWidth: 178
                            text: (modelData.provider === "Antigravity" ? "AGY · " + String(modelData.name).replace(" Models", "") :
                                (String(modelData.name).toLowerCase() === "codex" ? "Codex" : "Codex · " + modelData.name)) + " · " + (modelData.window >= 1440 ?
                                (modelData.window / 1440).toFixed(1).replace(/\.0$/, "") + "d" :
                                (modelData.window / 60).toFixed(1).replace(/\.0$/, "") + "h")
                            elide: Text.ElideRight
                            font: Tokens.font.body.small
                        }

                        StyledRect {
                            Layout.fillWidth: true
                            implicitHeight: 7
                            radius: Tokens.rounding.full
                            color: Colours.tPalette.surfaceContainerHighest
                            StyledRect {
                                width: parent.width * Math.max(0, Math.min(100, modelData.used)) / 100
                                height: parent.height
                                radius: parent.radius
                                color: modelData.used >= 90 ? Colours.palette.error : Colours.palette.primary
                            }
                        }
                        StyledText {
                            Layout.preferredWidth: 48
                            horizontalAlignment: Text.AlignRight
                            text: Math.round(modelData.used) + "%"
                            color: Colours.palette.onSurfaceVariant
                        }
                        StyledText {
                            Layout.preferredWidth: 110
                            horizontalAlignment: Text.AlignRight
                            text: modelData.reset ? "Resets " + Qt.formatDateTime(new Date(modelData.reset * 1000),
                                modelData.window >= 1440 ? "d MMM" : "HH:mm") : ""
                            color: Colours.palette.onSurfaceVariant
                            font: Tokens.font.body.small
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Tokens.spacing.small
            Action {
                label: AgentStatus.snapshot.preferredProvider === "antigravity" ? "Auto · AGY" : "Auto · Codex"
                icon: "auto_awesome"
                selected: root.agentChoice === "auto"
                onClicked: root.agentChoice = "auto"
            }
            Action {
                label: "Codex"
                icon: "smart_toy"
                selected: root.agentChoice === "codex"
                onClicked: root.agentChoice = "codex"
            }
            Action {
                label: "Antigravity"
                icon: "smart_toy"
                selected: root.agentChoice === "antigravity"
                onClicked: root.agentChoice = "antigravity"
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Tokens.spacing.small
            Action {
                label: "New"
                icon: "add"
                onClicked: AgentStatus.launch("launch", root.agentChoice)
            }
            Action {
                label: "Diagnose"
                icon: "build"
                onClicked: AgentStatus.launch("diagnose", root.agentChoice)
            }
            Action {
                label: "Sessions"
                icon: "history"
                onClicked: AgentStatus.launch("sessions", root.agentChoice)
            }
            Action {
                label: "AGY app"
                icon: "open_in_new"
                onClicked: AgentStatus.launch("antigravity-app", "antigravity")
            }
        }

        RowLayout {
            Layout.fillWidth: true
            StyledText {
                Layout.fillWidth: true
                text: "Sessions"
                font: Tokens.font.title.medium
            }
            Action {
                label: "Overview"
                icon: "dashboard"
                onClicked: AgentStatus.openOverview()
            }
        }

        Flickable {
            id: sessions
            Layout.fillWidth: true
            implicitHeight: Math.min(210, Math.max(64, sessionList.implicitHeight))
            contentHeight: sessionList.implicitHeight
            contentWidth: width
            clip: true
            flickableDirection: Flickable.VerticalFlick

            ColumnLayout {
                id: sessionList
                width: sessions.width
                spacing: Tokens.spacing.small

                StyledText {
                    Layout.fillWidth: true
                    visible: !AgentStatus.available || !AgentStatus.snapshot.groups.length
                    text: AgentStatus.available ? "No recorded sessions" : "Waiting for agent status"
                    color: Colours.palette.onSurfaceVariant
                }

                Repeater {
                    model: AgentStatus.available ? AgentStatus.snapshot.groups : []
                    delegate: StyledRect {
                        id: group
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: groupContent.implicitHeight + Tokens.padding.medium * 2
                        radius: Tokens.rounding.medium
                        color: Colours.tPalette.surfaceContainer

                        ColumnLayout {
                            id: groupContent
                            anchors.fill: parent
                            anchors.margins: Tokens.padding.medium
                            spacing: Tokens.spacing.extraSmall

                            Item {
                                Layout.fillWidth: true
                                implicitHeight: header.implicitHeight + Tokens.padding.extraSmall * 2
                                StateLayer {
                                    radius: Tokens.rounding.small
                                    onClicked: AgentStatus.openSwarm(group.modelData.root.id)
                                }
                                RowLayout {
                                    id: header
                                    anchors.fill: parent
                                    spacing: Tokens.spacing.small
                                    MaterialIcon {
                                        text: group.modelData.childCount ? "account_tree" : "smart_toy"
                                        color: root.statusColor(group.modelData.root.status)
                                        fontStyle: Tokens.font.icon.small
                                    }
                                    StyledText {
                                        Layout.fillWidth: true
                                        text: (group.modelData.root.source === "Antigravity" ? "AGY · " : "") + group.modelData.root.title
                                        font: Tokens.font.title.small
                                        elide: Text.ElideRight
                                    }
                                    StyledText {
                                        text: group.modelData.root.status
                                        color: root.statusColor(group.modelData.root.status)
                                        font: Tokens.font.body.small
                                    }
                                    MaterialIcon {
                                        text: "chevron_right"
                                        color: Colours.palette.onSurfaceVariant
                                        fontStyle: Tokens.font.icon.small
                                    }
                                }
                            }

                            Repeater {
                                model: group.modelData.children
                                delegate: RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.leftMargin: Tokens.padding.medium
                                    spacing: Tokens.spacing.small
                                    MaterialIcon {
                                        text: "subdirectory_arrow_right"
                                        color: root.statusColor(modelData.status)
                                        fontStyle: Tokens.font.icon.small
                                    }
                                    StyledText {
                                        Layout.fillWidth: true
                                        text: modelData.title
                                        elide: Text.ElideRight
                                        color: Colours.palette.onSurfaceVariant
                                    }
                                    StyledText {
                                        text: modelData.status
                                        color: root.statusColor(modelData.status)
                                    }
                                }
                            }
                            StyledText {
                                visible: group.modelData.childCount > group.modelData.children.length
                                text: "+" + (group.modelData.childCount - group.modelData.children.length) + " more agents"
                                color: Colours.palette.onSurfaceVariant
                            }
                        }
                    }
                }
            }
        }
    }

    component CountCard: StyledRect {
        id: card
        required property string icon
        required property string label
        required property int count
        required property color accent
        implicitHeight: cardLayout.implicitHeight + Tokens.padding.medium * 2
        implicitWidth: cardLayout.implicitWidth + Tokens.padding.medium * 2
        radius: Tokens.rounding.medium
        color: Colours.tPalette.surfaceContainer

        ColumnLayout {
            id: cardLayout
            anchors.fill: parent
            anchors.margins: Tokens.padding.medium
            spacing: Tokens.spacing.extraSmall
            RowLayout {
                MaterialIcon {
                    text: card.icon
                    color: card.accent
                    fontStyle: Tokens.font.icon.medium
                }
                StyledText {
                    text: AgentStatus.available ? card.count.toString() : "—"
                    color: card.accent
                    font: Tokens.font.title.large
                }
            }
            StyledText {
                text: card.label
                color: Colours.palette.onSurfaceVariant
            }
        }
    }

    component Action: StyledRect {
        id: action
        required property string label
        required property string icon
        property bool selected: false
        signal clicked()
        implicitWidth: actionLayout.implicitWidth + Tokens.padding.medium * 2
        implicitHeight: actionLayout.implicitHeight + Tokens.padding.small * 2
        radius: Tokens.rounding.full
        color: action.selected ? Colours.palette.secondaryContainer : Colours.tPalette.surfaceContainer

        StateLayer {
            radius: action.radius
            onClicked: action.clicked()
        }
        RowLayout {
            id: actionLayout
            anchors.centerIn: parent
            spacing: Tokens.spacing.small
            MaterialIcon {
                text: action.icon
                color: action.selected ? Colours.palette.onSecondaryContainer : Colours.palette.primary
                fontStyle: Tokens.font.icon.small
            }
            StyledText {
                text: action.label
                color: action.selected ? Colours.palette.onSecondaryContainer : Colours.palette.primary
            }
        }
    }
}
