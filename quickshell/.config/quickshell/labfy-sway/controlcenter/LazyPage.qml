import QtQuick

// WHY: une page n'est créée qu'à sa première ouverture, puis conservée pour
// garder son état et ne pas la reconstruire à chaque visite.
// CONTRACT: enfant direct du StackLayout, qui donne sa taille au Loader.
Loader {
    required property bool wanted
    property bool keep: false
    active: wanted || keep
    onLoaded: keep = true
}
