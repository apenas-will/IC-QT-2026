OPENQASM 2.0;
include "qelib1.inc";
qreg q[15];
u(0,0,pi/8) q[3];
cx q[3],q[0];
u(0,0,-pi/8) q[0];
cx q[3],q[0];
u(0,0,pi/8) q[0];
