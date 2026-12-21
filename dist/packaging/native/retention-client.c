/* No live owner/channel adapter exists yet. There is no argument or environment
 * bypass. In particular, the disconnected frame parser cannot grant admission.
 * Silent exit avoids blocking on inherited streams before custody is known. */
int retention_entry(void) {
    return 2;
}
