/* Minimal bionic stub: PROP_VALUE_MAX is 92 in bionic's <sys/system_properties.h>. */
#ifndef STUB_SYSTEM_PROPERTIES_H
#define STUB_SYSTEM_PROPERTIES_H
#define PROP_VALUE_MAX 92
int __system_property_get(const char* name, char* value);
#endif
